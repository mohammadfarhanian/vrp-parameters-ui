"""Streamlit interactions against isolated runtime files."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from vrp_ui.main import change_rows, widget_key
from vrp_ui.repository import JsonRepository, StaleConfigurationError

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "demo_store.seed.json"
DEFINITIONS = ROOT / "data" / "parameter_definitions.json"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime.json"
    monkeypatch.setenv("VRP_UI_DATA_FILE", str(runtime))
    return JsonRepository(runtime, SEED, DEFINITIONS)


def start():
    app = AppTest.from_file(str(ROOT / "vrp_ui" / "main.py"), default_timeout=30).run()
    assert not app.exception
    return app


def select_tab(app, label):
    # Programmatic tab selection uses the same keyed state as the browser.
    app.session_state["vrp_active_tab"] = label
    app.run()
    assert not app.exception


def review(app, scope):
    label = "Edit region" if scope == "region" else "Edit hub"
    if app.session_state["vrp_active_tab"] != label:
        select_tab(app, label)
    app.bottom.button(key=f"vrp_save_{scope}").click().run()


def epoch(app):
    state = app.session_state
    # AppTest session state is not a standard dictionary.
    return state["vrp_epoch"] if "vrp_epoch" in state else 0  # noqa: SIM401


def region_input(app, region, key):
    return app.number_input(key=widget_key(epoch(app), "region-value", region.id, key))


def hub_input(app, region, hub, key):
    return app.number_input(key=widget_key(epoch(app), "hub-value", region.id, hub.id, key))


def hub_checkbox(app, region, hub, key):
    return app.checkbox(key=widget_key(epoch(app), "hub-enabled", region.id, hub.id, key))


def alternate(repo, key, value):
    d = repo.definitions[key]
    return d.maximum if value != d.maximum else d.minimum


def test_region_save_and_no_change(repo):
    app = start()
    region = repo.load().regions[0]
    key = next(iter(region.parameters))
    value = alternate(repo, key, region.parameters[key])
    before = repo.data_path.read_bytes()
    region_input(app, region, key).set_value(value).run()
    assert not app.exception
    assert repo.data_path.read_bytes() == before
    review(app, "region")
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert repo.get_region(region.id).parameters[key] == value
    assert len(repo.load().history) == 1
    assert any("Saved" in message.value for message in app.success)
    review(app, "region")
    assert not app.exception
    assert len(repo.load().history) == 1
    assert any("No changes" in message.value for message in app.info)


def test_hub_override_enable_edit_remove(repo):
    app = start()
    region = repo.load().regions[0]
    hub = region.hubs[0]
    key = next(k for k in region.parameters if k not in hub.overrides)
    value = alternate(repo, key, region.parameters[key])
    assert hub_input(app, region, hub, key).disabled
    before = repo.data_path.read_bytes()
    hub_checkbox(app, region, hub, key).check().run()
    assert not app.exception
    assert not hub_input(app, region, hub, key).disabled
    hub_input(app, region, hub, key).set_value(value).run()
    assert repo.data_path.read_bytes() == before
    review(app, "hub")
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert repo.get_region(region.id).hubs[0].overrides[key] == value
    assert len(repo.load().history) == 1
    hub_checkbox(app, region, hub, key).uncheck().run()
    assert hub_input(app, region, hub, key).disabled
    review(app, "hub")
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert key not in repo.get_region(region.id).hubs[0].overrides
    assert len(repo.load().history) == 2


@pytest.mark.parametrize("scope", ["region", "hub"])
def test_stale_draft_rejected_after_rerun(repo, scope):
    app = start()
    region = repo.load().regions[0]
    hub = region.hubs[0]
    key = next(k for k in region.parameters if k not in hub.overrides)
    draft = alternate(repo, key, region.parameters[key])
    if scope == "region":
        region_input(app, region, key).set_value(draft).run()
    else:
        hub_checkbox(app, region, hub, key).check().run()
        hub_input(app, region, hub, key).set_value(draft).run()

    other = repo.load().regions[1]
    values = dict(other.parameters)
    values[key] = alternate(repo, key, values[key])
    repo.update_region(other.id, values, "other-editor")
    before = repo.data_path.read_bytes()

    # An unrelated interaction must not advance the old draft's revision.
    app.text_input(key="vrp_actor").set_value("draft-editor").run()
    assert any("older snapshot" in message.value for message in app.warning)
    review(app, scope)
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert any("outdated" in message.value for message in app.error)
    assert repo.data_path.read_bytes() == before
    app.button(key="vrp_reload").click().run()
    assert not app.exception
    assert not any("older snapshot" in message.value for message in app.warning)
    if scope == "region":
        assert region_input(app, region, key).value == region.parameters[key]
    else:
        assert not hub_checkbox(app, region, hub, key).value


def test_reset_requires_confirmation_and_refreshes_widgets(repo):
    app = start()
    region = repo.load().regions[0]
    key = next(iter(region.parameters))
    changed = alternate(repo, key, region.parameters[key])
    region_input(app, region, key).set_value(changed).run()
    review(app, "region")
    app.button(key="vrp_confirm_save").click().run()
    assert app.button(key="vrp_reset").disabled
    app.checkbox(key=widget_key(epoch(app), "confirm-reset")).check().run()
    assert not app.button(key="vrp_reset").disabled
    app.button(key="vrp_reset").click().run()
    assert not app.exception
    assert repo.load().history == []
    assert region_input(app, region, key).value == region.parameters[key]
    assert app.button(key="vrp_reset").disabled


def test_stale_reset_is_rejected(repo):
    app = start()
    region = repo.load().regions[0]
    key = next(iter(region.parameters))
    values = dict(region.parameters)
    values[key] = alternate(repo, key, values[key])
    app.checkbox(key=widget_key(epoch(app), "confirm-reset")).check().run()
    repo.update_region(region.id, values, "other-editor")
    before = repo.data_path.read_bytes()
    app.button(key="vrp_reset").click().run()
    assert not app.exception
    assert any("outdated" in message.value for message in app.error)
    assert repo.data_path.read_bytes() == before


def test_region_and_hub_selection_use_ids(repo):
    app = start()
    first, second = repo.load().regions
    key = next(iter(second.parameters))
    app.selectbox(key="vrp_region").select(second.id).run()
    assert not app.exception
    assert region_input(app, second, key).value == second.parameters[key]
    hub = second.hubs[-1]
    app.selectbox(key=widget_key(0, "edit-hub", second.id)).select(hub.id).run()
    assert not app.exception
    assert hub_checkbox(app, second, hub, key).value == (key in hub.overrides)
    app.selectbox(key="vrp_region").select(first.id).run()
    assert not app.exception
    assert region_input(app, first, key).value == first.parameters[key]
    assert repo.load().history == []


def test_reset_repository_revision_guard(repo):
    store, revision = repo.load_snapshot()
    region = store.regions[0]
    key = next(iter(region.parameters))
    values = dict(region.parameters)
    values[key] = alternate(repo, key, values[key])
    repo.update_region(region.id, values, "other-editor")
    before = repo.data_path.read_bytes()
    with pytest.raises(StaleConfigurationError):
        repo.reset(expected_revision=revision)
    assert repo.data_path.read_bytes() == before


@pytest.mark.parametrize("scope", ["region", "hub"])
def test_review_cancel_preserves_draft_without_writing(repo, scope):
    app = start()
    region = repo.load().regions[0]
    hub = region.hubs[0]
    key = next(k for k in region.parameters if k not in hub.overrides)
    draft = alternate(repo, key, region.parameters[key])
    before = repo.data_path.read_bytes()
    if scope == "region":
        region_input(app, region, key).set_value(draft).run()
    else:
        hub_checkbox(app, region, hub, key).check().run()
        hub_input(app, region, hub, key).set_value(draft).run()
    review(app, scope)
    assert not app.exception
    assert repo.data_path.read_bytes() == before
    pending = app.session_state["vrp_pending_save"]
    assert len(pending["rows"]) == 1
    assert pending["rows"][0]["Parameter"] == repo.definitions[key].label
    assert pending["rows"][0]["Proposed"] == f"{draft:g}"
    app.button(key="vrp_cancel_save").click().run()
    assert not app.exception
    assert "vrp_pending_save" not in app.session_state
    assert repo.data_path.read_bytes() == before
    if scope == "region":
        assert region_input(app, region, key).value == draft
    else:
        assert hub_checkbox(app, region, hub, key).value
        assert hub_input(app, region, hub, key).value == draft
    review(app, scope)
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert len(repo.load().history) == 1


def test_concurrent_change_while_confirmation_is_open(repo):
    app = start()
    region, other = repo.load().regions
    key = next(iter(region.parameters))
    draft = alternate(repo, key, region.parameters[key])
    region_input(app, region, key).set_value(draft).run()
    review(app, "region")
    assert not app.exception
    values = dict(other.parameters)
    values[key] = alternate(repo, key, values[key])
    repo.update_region(other.id, values, "other-editor")
    before = repo.data_path.read_bytes()
    app.button(key="vrp_confirm_save").click().run()
    assert not app.exception
    assert any("outdated" in message.value for message in app.error)
    assert repo.data_path.read_bytes() == before
    assert region_input(app, region, key).value == draft


def test_review_distinguishes_override_operations(repo):
    region = repo.load().regions[0]
    hub = region.hubs[0]
    add_key = next(k for k in region.parameters if k not in hub.overrides)
    change_key, remove_key = list(hub.overrides)[:2]
    values = dict(hub.overrides)
    # Explicit override equal to the inherited value is still an addition.
    values[add_key] = region.parameters[add_key]
    values[change_key] = alternate(repo, change_key, values[change_key])
    del values[remove_key]
    rows = change_rows(list(repo.definitions.values()), region, values, hub)
    by_action = {row["Action"]: row for row in rows}
    assert len(rows) == 3
    assert by_action["Add override"]["Previous"].endswith("(inherited)")
    assert by_action["Remove override"]["Proposed"].endswith("(inherited)")
    assert by_action["Change override"]["Proposed"] == f"{values[change_key]:g}"


def test_sticky_toolbar_tracks_active_editor_and_keeps_drafts(repo):
    app = start()
    assert not app.bottom.button
    region = repo.load().regions[0]
    key = next(iter(region.parameters))
    draft = alternate(repo, key, region.parameters[key])
    before = repo.data_path.read_bytes()

    select_tab(app, "Edit region")
    assert [button.key for button in app.bottom.button] == ["vrp_save_region"]
    region_input(app, region, key).set_value(draft).run()
    assert any("Pending parameter changes: 1" in c.value for c in app.bottom.caption)

    select_tab(app, "Edit hub")
    assert [button.key for button in app.bottom.button] == ["vrp_save_hub"]
    select_tab(app, "History")
    assert not app.bottom.button
    select_tab(app, "Edit region")
    assert region_input(app, region, key).value == draft
    assert any("Pending parameter changes: 1" in c.value for c in app.bottom.caption)
    assert repo.data_path.read_bytes() == before
