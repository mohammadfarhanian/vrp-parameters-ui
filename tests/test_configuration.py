import csv
import io
import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from vrp_ui.configuration import effective_parameters, history_csv, region_snapshot
from vrp_ui.models import AppData, ChangeEvent, ParameterDefinition


@pytest.fixture
def dataset():
    return {
        "version": 1,
        "regions": [
            {
                "id": "north",
                "name": "North",
                "effective_hour": 4,
                "parameters": {"a": 2, "b": 3},
                "hubs": [
                    {"id": "one", "name": "Hub", "overrides": {"a": 5}},
                    {"id": "two", "name": "Hub", "overrides": {}},
                ],
            },
        ],
    }


@pytest.fixture
def event():
    return {
        "timestamp": "2026-01-01T10:00:00+00:00",
        "actor": "demo-user",
        "region_id": "north",
        "region_name": "North",
        "scope": "hub",
        "target_id": "one",
        "target_name": "Hub",
        "parameter": "a",
        "old_value": None,
        "new_value": 5,
    }


@pytest.mark.parametrize("version", [0, 2, True, "1"])
def test_unsupported_version(dataset, version):
    dataset["version"] = version
    with pytest.raises(ValidationError):
        AppData.model_validate(dataset)


@pytest.mark.parametrize("hour", [-1, 24, 1.5, True, "4"])
def test_invalid_effective_hour(dataset, hour):
    dataset["regions"][0]["effective_hour"] = hour
    with pytest.raises(ValidationError):
        AppData.model_validate(dataset)


@pytest.mark.parametrize("field", ["id", "name"])
@pytest.mark.parametrize("target", ["region", "hub"])
def test_blank_identifiers(dataset, target, field):
    region = dataset["regions"][0]
    obj = region if target == "region" else region["hubs"][0]
    obj[field] = " "
    with pytest.raises(ValidationError):
        AppData.model_validate(dataset)


def test_empty_store_rejected(dataset):
    dataset["regions"] = []
    with pytest.raises(ValidationError):
        AppData.model_validate(dataset)


def test_duplicate_region_ids_rejected(dataset):
    dataset["regions"].append(deepcopy(dataset["regions"][0]))
    with pytest.raises(ValidationError, match="Region IDs"):
        AppData.model_validate(dataset)


def test_duplicate_hub_ids_rejected(dataset):
    region = dataset["regions"][0]
    region["hubs"][1]["id"] = region["hubs"][0]["id"]
    with pytest.raises(ValidationError, match="Hub IDs"):
        AppData.model_validate(dataset)


def test_duplicate_display_names_allowed(dataset):
    store = AppData.model_validate(dataset)
    assert len(store.regions[0].hubs) == 2


@pytest.mark.parametrize("minimum,maximum,default", [(10, 0, 5), (0, 10, 11)])
def test_invalid_definition_range(minimum, maximum, default):
    with pytest.raises(ValidationError):
        ParameterDefinition(
            key="a",
            label="A",
            description="Test",
            category="Test",
            minimum=minimum,
            maximum=maximum,
            default=default,
            step=1,
        )


@pytest.mark.parametrize("timestamp", ["bad", "2026-01-01T10:00:00", "2026-01-01T10:00:00+01:00"])
def test_invalid_history_timestamp(event, timestamp):
    event["timestamp"] = timestamp
    with pytest.raises(ValidationError):
        ChangeEvent.model_validate(event)


def test_no_change_history_rejected(event):
    event["old_value"] = event["new_value"]
    with pytest.raises(ValidationError):
        ChangeEvent.model_validate(event)


def test_region_history_requires_two_values(event):
    event.update(scope="region", target_id="north")
    with pytest.raises(ValidationError):
        ChangeEvent.model_validate(event)


def test_hub_add_and_remove_history(event):
    assert ChangeEvent.model_validate(event).old_value is None
    event.update(old_value=5, new_value=None)
    assert ChangeEvent.model_validate(event).new_value is None


def test_inheritance_and_override_isolation(dataset):
    region = AppData.model_validate(dataset).regions[0]
    first, second = region.hubs
    assert effective_parameters(region, first) == {"a": 5, "b": 3}
    assert effective_parameters(region, second) == {"a": 2, "b": 3}
    region.parameters.update(a=7, b=8)
    assert effective_parameters(region, first) == {"a": 5, "b": 8}
    assert effective_parameters(region, second) == {"a": 7, "b": 8}
    first.overrides.clear()
    assert effective_parameters(region, first) == {"a": 7, "b": 8}
    first.overrides["a"] = 7  # equal to the current default, still an override
    region.parameters["a"] = 9
    assert effective_parameters(region, first)["a"] == 7
    result = effective_parameters(region, first)
    result["b"] = 999
    assert region.parameters["b"] == 8
    assert second.overrides == {}


def test_json_snapshot(dataset):
    region = AppData.model_validate(dataset).regions[0]
    snapshot = region_snapshot(region)
    serialized = json.loads(json.dumps(snapshot, allow_nan=False))
    assert serialized["effective_hour"] == 4
    assert serialized["hubs"][0]["effective_parameters"] == {"a": 5, "b": 3}
    assert serialized["hubs"][1]["effective_parameters"] == {"a": 2, "b": 3}
    snapshot["parameters"]["a"] = 999
    snapshot["hubs"][0]["overrides"]["a"] = 999
    assert region.parameters["a"] == 2
    assert region.hubs[0].overrides["a"] == 5


@pytest.mark.parametrize(
    "actor", ["=1+1", "+1", "-1", "@SUM(A1)", "  =1", "\ttext", "\ntext", "＝1"]
)
def test_csv_neutralizes_formula_like_strings(event, actor):
    event["actor"] = actor
    rows = [ChangeEvent.model_validate(event).model_dump()]
    exported = list(csv.DictReader(io.StringIO(history_csv(rows))))
    assert exported[0]["actor"] == "'" + actor
    assert rows[0]["actor"] == actor


def test_csv_normal_text_numeric_values_and_order(event):
    event.update(actor='Demo, "editor"', old_value=-2, new_value=3)
    first = ChangeEvent.model_validate(event).model_dump()
    second = {**first, "actor": "another"}
    reader = csv.DictReader(io.StringIO(history_csv([first, second])))
    assert reader.fieldnames == list(first)
    rows = list(reader)
    assert rows[0]["actor"] == 'Demo, "editor"'
    assert rows[0]["old_value"] == "-2.0"
    assert rows[1]["actor"] == "another"
    assert history_csv([]) == ""


def test_repository_history_matches_successful_changes(tmp_path, dataset):
    from vrp_ui.repository import JsonRepository

    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps(dataset))
    definitions = [
        {
            "key": key,
            "label": key,
            "description": "Synthetic parameter",
            "category": "Test",
            "minimum": 0,
            "maximum": 10,
            "step": 1,
            "default": 2,
        }
        for key in ("a", "b")
    ]
    path = tmp_path / "parameter_definitions.json"
    path.write_text(json.dumps(definitions))
    repo = JsonRepository(tmp_path / "runtime.json", seed, path)
    assert repo.update_region("north", {"a": 4, "b": 6}, "demo-editor") == 2
    assert repo.update_hub("north", "two", {"a": 4}, "demo-editor") == 1
    assert repo.update_hub("north", "two", {"a": 7}, "demo-editor") == 1
    assert repo.update_hub("north", "two", {}, "demo-editor") == 1
    before = repo.data_path.read_bytes()
    assert repo.update_hub("north", "two", {}, "demo-editor") == 0
    assert repo.data_path.read_bytes() == before
    events = repo.load().history
    assert [(e.scope, e.parameter, e.old_value, e.new_value) for e in events] == [
        ("hub", "a", 7, None),
        ("hub", "a", 4, 7),
        ("hub", "a", None, 4),
        ("region", "a", 2, 4),
        ("region", "b", 3, 6),
    ]
    assert all(e.actor == "demo-editor" and e.region_id == "north" for e in events)
    assert all(e.region_name == "North" and e.timestamp.endswith("+00:00") for e in events)
    assert all(e.target_id == "two" and e.target_name == "Hub" for e in events[:3])
    assert all(e.target_id == "north" and e.target_name == "North" for e in events[3:])
