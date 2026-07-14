import csv
import io
import json
import os
from collections import defaultdict
from pathlib import Path

import streamlit as st

from vrp_ui.models import ParameterDefinition, Region
from vrp_ui.repository import JsonRepository, load_definitions

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = Path(os.getenv("VRP_UI_DATA_FILE", ROOT / "data" / "demo_store.json"))
SEED_PATH = ROOT / "data" / "demo_store.seed.json"
DEFINITIONS_PATH = ROOT / "data" / "parameter_definitions.json"


@st.cache_resource
def get_repository() -> JsonRepository:
    return JsonRepository(DATA_PATH, SEED_PATH)


@st.cache_data
def get_definitions() -> list[ParameterDefinition]:
    return load_definitions(DEFINITIONS_PATH)


def grouped_definitions(
    definitions: list[ParameterDefinition],
) -> dict[str, list[ParameterDefinition]]:
    groups: dict[str, list[ParameterDefinition]] = defaultdict(list)
    for definition in definitions:
        groups[definition.category].append(definition)
    return dict(groups)


def number_input(
    definition: ParameterDefinition,
    value: float,
    key: str,
    disabled: bool = False,
) -> float:
    label = definition.label
    if definition.unit:
        label = f"{label} ({definition.unit})"

    integer_input = all(
        number.is_integer()
        for number in (
            definition.minimum,
            definition.maximum,
            definition.step,
            float(value),
        )
    )
    if integer_input:
        result = st.number_input(
            label,
            min_value=int(definition.minimum),
            max_value=int(definition.maximum),
            value=int(value),
            step=int(definition.step),
            help=definition.description,
            key=key,
            disabled=disabled,
        )
    else:
        result = st.number_input(
            label,
            min_value=float(definition.minimum),
            max_value=float(definition.maximum),
            value=float(value),
            step=float(definition.step),
            help=definition.description,
            key=key,
            disabled=disabled,
        )
    return float(result)


def render_parameter_form(
    *,
    definitions: list[ParameterDefinition],
    current_values: dict[str, float],
    key_prefix: str,
) -> dict[str, float]:
    values: dict[str, float] = {}
    for category, items in grouped_definitions(definitions).items():
        with st.expander(category, expanded=category in {"Travel model", "Route limits"}):
            columns = st.columns(2)
            for index, definition in enumerate(items):
                with columns[index % 2]:
                    current = current_values.get(definition.key, definition.default)
                    values[definition.key] = number_input(
                        definition,
                        current,
                        f"{key_prefix}_{definition.key}",
                    )
    return values


def render_hub_form(
    *,
    definitions: list[ParameterDefinition],
    region_values: dict[str, float],
    overrides: dict[str, float],
    key_prefix: str,
) -> dict[str, float]:
    updated: dict[str, float] = {}
    for category, items in grouped_definitions(definitions).items():
        with st.expander(category, expanded=category == "Vehicle limits"):
            for definition in items:
                enabled = st.checkbox(
                    f"Override {definition.label}",
                    value=definition.key in overrides,
                    key=f"{key_prefix}_enabled_{definition.key}",
                )
                effective_value = overrides.get(
                    definition.key,
                    region_values.get(definition.key, definition.default),
                )
                value = number_input(
                    definition,
                    effective_value,
                    f"{key_prefix}_value_{definition.key}",
                    disabled=not enabled,
                )
                if enabled:
                    updated[definition.key] = value
                st.caption(
                    f"Region default: {region_values.get(definition.key, definition.default):g}"
                )
                st.divider()
    return updated


def history_csv(rows: list[dict[str, object]]) -> str:
    if not rows:
        return ""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def region_snapshot(region: Region) -> dict[str, object]:
    hubs = []
    for hub in region.hubs:
        effective = dict(region.parameters)
        effective.update(hub.overrides)
        hubs.append(
            {
                "id": hub.id,
                "name": hub.name,
                "overrides": hub.overrides,
                "effective_parameters": effective,
            }
        )
    return {
        "id": region.id,
        "name": region.name,
        "effective_hour": region.effective_hour,
        "parameters": region.parameters,
        "hubs": hubs,
    }


def main() -> None:
    st.set_page_config(
        page_title="VRP Parameters UI",
        page_icon="🚚",
        layout="wide",
    )

    repository = get_repository()
    definitions = get_definitions()
    store = repository.load()

    st.title("VRP Parameters UI")
    st.caption(
        "A small dashboard for reviewing region defaults, managing hub overrides, "
        "and keeping a local change history."
    )

    with st.sidebar:
        st.header("Controls")
        st.info("This public version uses fictional data stored in a local JSON file.")
        actor = st.text_input("Editor name", value="demo-user")
        region_options = {region.name: region.id for region in store.regions}
        selected_name = st.selectbox("Region", list(region_options))
        region_id = region_options[selected_name]

        st.divider()
        if st.button("Reset demo data", use_container_width=True):
            repository.reset()
            st.success("Demo data restored")
            st.rerun()

    region = repository.get_region(region_id)
    snapshot = region_snapshot(region)
    overview_tab, region_tab, hub_tab, history_tab = st.tabs(
        ["Overview", "Edit region", "Edit hub", "History"]
    )

    with overview_tab:
        metric_1, metric_2, metric_3 = st.columns(3)
        metric_1.metric("Region", region.name)
        metric_2.metric("Effective hour", f"{region.effective_hour:02d}:00")
        metric_3.metric("Hubs", len(region.hubs))

        st.subheader("Region parameters")
        st.json(region.parameters)

        selected_hub_name = st.selectbox(
            "Hub details",
            ["None"] + [hub.name for hub in region.hubs],
            key="overview_hub",
        )
        if selected_hub_name != "None":
            hub = next(item for item in region.hubs if item.name == selected_hub_name)
            effective = dict(region.parameters)
            effective.update(hub.overrides)
            left, right = st.columns(2)
            with left:
                st.markdown("**Overrides**")
                st.json(hub.overrides)
            with right:
                st.markdown("**Effective parameters**")
                st.json(effective)

        st.download_button(
            "Download region snapshot",
            data=json.dumps(snapshot, indent=2),
            file_name=f"{region.id}-parameters.json",
            mime="application/json",
        )

    with region_tab:
        st.subheader(f"Edit defaults for {region.name}")
        with st.form(f"region_form_{region.id}"):
            values = render_parameter_form(
                definitions=definitions,
                current_values=region.parameters,
                key_prefix=f"region_{region.id}",
            )
            submitted = st.form_submit_button("Save region changes", type="primary")

        if submitted:
            change_count = repository.update_region(region.id, values, actor.strip())
            if change_count:
                st.success(f"Saved {change_count} parameter change(s)")
                st.rerun()
            else:
                st.info("No changes detected")

    with hub_tab:
        if not region.hubs:
            st.info("This region has no hubs")
        else:
            hub_by_name = {hub.name: hub for hub in region.hubs}
            hub_name = st.selectbox("Hub", list(hub_by_name), key="edit_hub")
            hub = hub_by_name[hub_name]
            st.caption("Only selected overrides are stored. Other values use region defaults.")

            with st.form(f"hub_form_{region.id}_{hub.id}"):
                overrides = render_hub_form(
                    definitions=definitions,
                    region_values=region.parameters,
                    overrides=hub.overrides,
                    key_prefix=f"hub_{region.id}_{hub.id}",
                )
                submitted = st.form_submit_button("Save hub overrides", type="primary")

            if submitted:
                change_count = repository.update_hub(
                    region.id,
                    hub.id,
                    overrides,
                    actor.strip(),
                )
                if change_count:
                    st.success(f"Saved {change_count} override change(s)")
                    st.rerun()
                else:
                    st.info("No changes detected")

    with history_tab:
        rows = [event.model_dump() for event in store.history if event.region_id == region.id]
        scope = st.selectbox("Scope", ["All", "region", "hub"])
        if scope != "All":
            rows = [row for row in rows if row["scope"] == scope]

        if rows:
            st.dataframe(rows, use_container_width=True, hide_index=True)
            st.download_button(
                "Download history as CSV",
                data=history_csv(rows),
                file_name=f"{region.id}-history.csv",
                mime="text/csv",
            )
        else:
            st.info("No changes have been recorded for this region")


if __name__ == "__main__":
    main()
