import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event

import pytest

from vrp_ui.repository import JsonRepository, StaleConfigurationError


@pytest.fixture
def repo(tmp_path):
    definitions = [
        {
            "key": key,
            "label": key,
            "description": "Synthetic test parameter",
            "category": "Test",
            "minimum": 0,
            "maximum": 10,
            "step": 1,
            "default": 2,
        }
        for key in ("a", "b")
    ]
    seed = {
        "version": 1,
        "regions": [
            {
                "id": region_id,
                "name": region_id,
                "effective_hour": 4,
                "parameters": {"a": 2, "b": 2},
                "hubs": [{"id": "hub", "name": "Hub", "overrides": {}}],
            }
            for region_id in ("north", "south")
        ],
        "history": [],
    }
    (tmp_path / "parameter_definitions.json").write_text(json.dumps(definitions))
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(json.dumps(seed))
    return JsonRepository(tmp_path / "store.json", seed_path)


def sibling(repo):
    return JsonRepository(repo.data_path, repo.seed_path)


def test_concurrent_distinct_updates_preserved(repo):
    second = sibling(repo)
    barrier = Barrier(2)

    def update(instance, region_id, value):
        barrier.wait(timeout=10)
        return instance.update_region(region_id, {"a": value, "b": 2}, region_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(update, repo, "north", 4)
        b = pool.submit(update, second, "south", 5)
        assert a.result(timeout=15) == b.result(timeout=15) == 1
    store = repo.load()
    assert [r.parameters["a"] for r in store.regions] == [4, 5]
    assert {e.region_id for e in store.history} == {"north", "south"}
    assert len(store.history) == 2


def test_lock_held_during_read_and_write(repo, monkeypatch):
    # A separate Python process must not be able to acquire the lock while
    # the repository is reading or saving inside its write transaction.
    probe = """
import fcntl
import sys
with open(sys.argv[1], 'a+b') as handle:
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    sys.exit(1)
"""
    load, save = repo.load, repo._save
    observations = []

    def check_locked():
        result = subprocess.run(
            [sys.executable, "-c", probe, str(repo.lock_path)],
            check=False,
            timeout=10,
        )
        assert result.returncode == 0

    def checked_load():
        check_locked()
        observations.append("read")
        return load()

    def checked_save(store):
        check_locked()
        observations.append("write")
        return save(store)

    monkeypatch.setattr(repo, "load", checked_load)
    monkeypatch.setattr(repo, "_save", checked_save)
    assert repo.update_region("north", {"a": 5, "b": 2}, "tester") == 1
    assert observations == ["read", "write"]
    result = subprocess.run(
        [sys.executable, "-c", probe, str(repo.lock_path)], check=False, timeout=10
    )
    assert result.returncode == 1  # lock is released after the transaction


def test_stale_region_submission_is_rejected(repo):
    second = sibling(repo)
    _, revision = second.load_snapshot()
    assert repo.update_region("north", {"a": 4, "b": 2}, "a", expected_revision=revision) == 1
    before = repo.data_path.read_bytes()
    with pytest.raises(StaleConfigurationError, match="Reload"):
        second.update_region("north", {"a": 2, "b": 5}, "b", expected_revision=revision)
    assert repo.data_path.read_bytes() == before
    assert len(repo.load().history) == 1
    _, latest = second.load_snapshot()
    assert second.update_region("north", {"a": 4, "b": 5}, "b", expected_revision=latest) == 1


def test_stale_hub_submission_is_rejected(repo):
    _, revision = repo.load_snapshot()
    repo.update_region("north", {"a": 5, "b": 2}, "a")
    before = repo.data_path.read_bytes()
    with pytest.raises(StaleConfigurationError):
        sibling(repo).update_hub("north", "hub", {"a": 3}, "b", expected_revision=revision)
    assert repo.data_path.read_bytes() == before


def test_no_change_keeps_revision_and_bytes(repo):
    _, revision = repo.load_snapshot()
    before = repo.data_path.read_bytes()
    assert repo.update_region("north", {"a": 2, "b": 2}, "a", expected_revision=revision) == 0
    assert repo.load_snapshot()[1] == revision
    assert repo.data_path.read_bytes() == before


@pytest.mark.parametrize("operation", ["update", "reset", "initialize"])
@pytest.mark.parametrize("failure", ["replace", "serialize", "fsync"])
def test_failed_writes_preserve_store_and_cleanup(repo, monkeypatch, operation, failure):
    repo.update_region("north", {"a": 5, "b": 2}, "a")
    before = repo.data_path.read_bytes()
    seed_before = repo.seed_path.read_bytes()
    fresh = repo.data_path.with_name("fresh.json")

    def fail(*args, **kwargs):
        raise OSError("simulated write failure")

    with monkeypatch.context() as mp:
        if failure == "replace":
            mp.setattr(Path, "replace", fail)
        elif failure == "serialize":
            mp.setattr("vrp_ui.repository.json.dump", fail)
        else:
            mp.setattr("vrp_ui.repository.os.fsync", fail)
        with pytest.raises(OSError, match="simulated"):
            if operation == "update":
                repo.update_region("north", {"a": 7, "b": 2}, "b")
            elif operation == "reset":
                repo.reset()
            else:
                JsonRepository(fresh, repo.seed_path)
    assert repo.data_path.read_bytes() == before
    assert repo.seed_path.read_bytes() == seed_before
    assert not fresh.exists()
    assert not list(repo.data_path.parent.glob(".*.tmp"))
    # A failed operation must release its lock and allow subsequent writes.
    assert repo.update_region("north", {"a": 6, "b": 2}, "c") == 1


def test_reset_validates_seed_before_replacement(repo):
    repo.update_region("north", {"a": 5, "b": 2}, "a")
    before = repo.data_path.read_bytes()
    repo.seed_path.write_text("{invalid JSON")
    with pytest.raises(ValueError):
        repo.reset()
    assert repo.data_path.read_bytes() == before


def test_reset_restores_seed_and_rejects_previous_revision(repo):
    repo.update_region("north", {"a": 5, "b": 2}, "a")
    _, revision = repo.load_snapshot()
    repo.reset()
    assert json.loads(repo.data_path.read_text()) == json.loads(repo.seed_path.read_text())
    with pytest.raises(StaleConfigurationError):
        repo.update_region("north", {"a": 6, "b": 2}, "a", expected_revision=revision)


def test_reset_can_recover_corrupt_runtime(repo):
    repo.data_path.write_text("{invalid JSON")
    with pytest.raises(ValueError):
        repo.load()
    repo.reset()
    assert json.loads(repo.data_path.read_text()) == json.loads(repo.seed_path.read_text())


def test_reset_serializes_with_update(repo, monkeypatch):
    second = sibling(repo)
    saving = Event()
    release = Event()
    resetting = Event()
    save = repo._save

    def paused_save(store):
        saving.set()
        assert release.wait(timeout=10)
        return save(store)

    def reset():
        resetting.set()
        second.reset()

    monkeypatch.setattr(repo, "_save", paused_save)
    with ThreadPoolExecutor(max_workers=2) as pool:
        update = pool.submit(repo.update_region, "north", {"a": 5, "b": 2}, "a")
        try:
            assert saving.wait(timeout=10)
            resetting_future = pool.submit(reset)
            assert resetting.wait(timeout=10)
        finally:
            release.set()
        assert update.result(timeout=15) == 1
        resetting_future.result(timeout=15)
    assert repo.get_region("north").parameters == {"a": 2, "b": 2}
    assert repo.load().history == []


def test_runtime_cannot_overwrite_definitions(repo):
    path = repo.seed_path.with_name("parameter_definitions.json")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="definitions"):
        JsonRepository(path, repo.seed_path, path)
    assert path.read_bytes() == before
