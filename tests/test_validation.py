import json
from pathlib import Path

import pytest

from vrp_ui.repository import JsonRepository, load_definitions

DATA = Path(__file__).resolve().parents[1] / "data"
SEED = DATA / "demo_store.seed.json"
DEFINITIONS = DATA / "parameter_definitions.json"


@pytest.fixture
def repo(tmp_path):
    return JsonRepository(
        tmp_path / "store.json",
        SEED,
        DEFINITIONS,
    )


@pytest.mark.parametrize(
    "bad_value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        False,
        "9.5",
        None,
    ],
)
@pytest.mark.parametrize("scope", ["region", "hub"])
def test_invalid_numeric_values(repo, bad_value, scope):
    region = repo.load().regions[0]
    hub = region.hubs[0]
    key = next(iter(region.parameters))

    before = repo.data_path.read_bytes()

    with pytest.raises(ValueError):
        if scope == "region":
            values = dict(region.parameters)
            values[key] = bad_value
            repo.update_region(region.id, values, "tester")
        else:
            values = dict(hub.overrides)
            values[key] = bad_value
            repo.update_hub(region.id, hub.id, values, "tester")

    assert repo.data_path.read_bytes() == before
    assert repo.load().history == []


@pytest.mark.parametrize(
    "problem",
    ["below-minimum", "above-maximum", "unknown", "missing"],
)
def test_invalid_region_configuration(repo, problem):
    region = repo.load().regions[0]
    definition = next(iter(repo.definitions.values()))
    values = dict(region.parameters)
    key = definition.key

    if problem == "below-minimum":
        values[key] = definition.minimum - 1
    elif problem == "above-maximum":
        values[key] = definition.maximum + 1
    elif problem == "unknown":
        values["unknown_parameter"] = 123.0
    else:
        values.pop(key)

    before = repo.data_path.read_bytes()

    with pytest.raises(ValueError):
        repo.update_region(region.id, values, "tester")

    assert repo.data_path.read_bytes() == before
    assert repo.load().history == []


@pytest.mark.parametrize(
    "problem",
    ["below-minimum", "above-maximum", "unknown"],
)
def test_invalid_hub_configuration(repo, problem):
    region = repo.load().regions[0]
    hub = region.hubs[0]
    definition = next(iter(repo.definitions.values()))
    overrides = dict(hub.overrides)

    if problem == "below-minimum":
        overrides[definition.key] = definition.minimum - 1
    elif problem == "above-maximum":
        overrides[definition.key] = definition.maximum + 1
    else:
        overrides["unknown_parameter"] = 123.0

    before = repo.data_path.read_bytes()

    with pytest.raises(ValueError):
        repo.update_hub(region.id, hub.id, overrides, "tester")

    assert repo.data_path.read_bytes() == before
    assert repo.load().history == []


def test_valid_region_update(repo):
    region = repo.load().regions[0]
    definition = next(iter(repo.definitions.values()))
    values = dict(region.parameters)
    key = definition.key

    values[key] = definition.maximum if values[key] != definition.maximum else definition.minimum

    assert repo.update_region(region.id, values, "tester") == 1
    assert repo.get_region(region.id).parameters == values
    assert len(repo.load().history) == 1

    assert repo.update_region(region.id, values, "tester") == 0
    assert len(repo.load().history) == 1


def test_partial_hub_override(repo):
    region = repo.load().regions[0]
    hub = region.hubs[0]

    definition = next(d for d in repo.definitions.values() if d.key not in hub.overrides)

    overrides = dict(hub.overrides)
    overrides[definition.key] = definition.minimum

    assert repo.update_hub(region.id, hub.id, overrides, "tester") == 1

    updated = repo.get_region(region.id).hubs[0]
    assert updated.overrides == overrides

    assert repo.update_hub(region.id, hub.id, dict(hub.overrides), "tester") == 1

    assert repo.get_region(region.id).hubs[0].overrides == hub.overrides


def test_duplicate_definitions_rejected(tmp_path):
    definitions = json.loads(DEFINITIONS.read_text())
    definitions.append(definitions[0])

    path = tmp_path / "definitions.json"
    path.write_text(json.dumps(definitions))

    with pytest.raises(ValueError, match="Duplicate"):
        load_definitions(path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("minimum", float("-inf")),
        ("maximum", float("inf")),
        ("default", float("nan")),
        ("step", 0),
        ("step", -1),
    ],
)
def test_invalid_definition_values(tmp_path, field, value):
    definitions = json.loads(DEFINITIONS.read_text())
    definitions[0][field] = value

    path = tmp_path / "definitions.json"
    path.write_text(json.dumps(definitions))

    with pytest.raises(ValueError):
        load_definitions(path)


def test_invalid_existing_store_rejected(repo):
    data = json.loads(repo.data_path.read_text())
    key = next(iter(data["regions"][0]["parameters"]))
    data["regions"][0]["parameters"].pop(key)

    repo.data_path.write_text(json.dumps(data))
    before = repo.data_path.read_bytes()

    with pytest.raises(ValueError, match="Missing"):
        repo.load()

    assert repo.data_path.read_bytes() == before


def test_invalid_seed_not_copied(tmp_path):
    seed = tmp_path / "invalid-seed.json"
    runtime = tmp_path / "runtime.json"

    data = json.loads(SEED.read_text())
    data["regions"][0]["parameters"]["unknown"] = 1.0

    seed.write_text(json.dumps(data))

    with pytest.raises(ValueError, match="Unknown"):
        JsonRepository(runtime, seed, DEFINITIONS)

    assert not runtime.exists()


def test_seed_cannot_be_runtime_storage():
    with pytest.raises(ValueError, match="seed"):
        JsonRepository(SEED, SEED, DEFINITIONS)
