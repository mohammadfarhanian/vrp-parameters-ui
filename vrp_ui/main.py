import json
import os
from collections import defaultdict
from pathlib import Path

import streamlit as st

from vrp_ui.configuration import effective_parameters, history_csv, region_snapshot
from vrp_ui.models import Hub, ParameterDefinition, Region
from vrp_ui.repository import JsonRepository, StaleConfigurationError

ROOT = Path(__file__).resolve().parents[1]
SEED_PATH = ROOT / "data" / "demo_store.seed.json"
DEFINITIONS_PATH = ROOT / "data" / "parameter_definitions.json"


def widget_key(epoch: int, *parts: str) -> str:
    return json.dumps([epoch, *parts], separators=(",", ":"))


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
        for number in (definition.minimum, definition.maximum, definition.step, float(value))
    )
    cast = int if integer_input else float
    return float(
        st.number_input(
            label,
            min_value=cast(definition.minimum),
            max_value=cast(definition.maximum),
            value=cast(value),
            step=cast(definition.step),
            help=definition.description,
            key=key,
            disabled=disabled,
        )
    )


def render_region_inputs(
    definitions: list[ParameterDefinition], region: Region, epoch: int
) -> dict[str, float]:
    values: dict[str, float] = {}
    for category, items in grouped_definitions(definitions).items():
        with st.expander(category, expanded=category in {"Travel model", "Route limits"}):
            columns = st.columns(2)
            for index, definition in enumerate(items):
                with columns[index % 2]:
                    values[definition.key] = number_input(
                        definition,
                        region.parameters[definition.key],
                        widget_key(epoch, "region-value", region.id, definition.key),
                    )
    return values


def render_hub_inputs(
    definitions: list[ParameterDefinition], region: Region, hub: Hub, epoch: int
) -> dict[str, float]:
    updated: dict[str, float] = {}
    for category, items in grouped_definitions(definitions).items():
        with st.expander(category, expanded=category == "Vehicle limits"):
            for definition in items:
                key = definition.key
                enabled = st.checkbox(
                    f"Override {definition.label}",
                    value=key in hub.overrides,
                    key=widget_key(epoch, "hub-enabled", region.id, hub.id, key),
                )
                value = number_input(
                    definition,
                    hub.overrides.get(key, region.parameters[key]),
                    widget_key(epoch, "hub-value", region.id, hub.id, key),
                    disabled=not enabled,
                )
                if enabled:
                    updated[key] = value
                st.caption(f"Region default: {region.parameters[key]:g}")
                st.divider()
    return updated


def parameter_rows(
    definitions: list[ParameterDefinition], region: Region, hub: Hub | None = None
) -> list[dict[str, object]]:
    effective = effective_parameters(region, hub) if hub is not None else region.parameters
    return [
        {
            "Category": d.category,
            "Parameter": d.label,
            "Unit": d.unit or "—",
            "Value": effective[d.key],
            "Source": "Hub override" if hub is not None and d.key in hub.overrides else "Region",
        }
        for d in definitions
    ]


def refresh(message: str | None = None) -> None:
    """Discard all drafts and start a fresh snapshot/widget generation."""
    st.session_state.pop("vrp_snapshot", None)
    st.session_state["vrp_epoch"] = st.session_state.get("vrp_epoch", 0) + 1
    if message:
        st.session_state["vrp_flash"] = message
    st.rerun()


def report_save_error(exc: Exception) -> None:
    if isinstance(exc, StaleConfigurationError):
        st.error("Your draft is outdated. Reload latest configuration before saving.")
    elif isinstance(exc, OSError):
        st.error("Storage operation failed. Check local file permissions and retry.")
    else:
        st.error(f"Configuration was not saved: {exc}")


def main() -> None:
    st.set_page_config(page_title="VRP Parameters UI", page_icon="🚚", layout="wide")
    st.title("VRP Parameters UI")
    st.caption("Regional routing defaults, hub overrides and local change history.")

    try:
        repository = JsonRepository(
            Path(os.getenv("VRP_UI_DATA_FILE", str(ROOT / "data" / "demo_store.json"))),
            SEED_PATH,
            DEFINITIONS_PATH,
        )
        latest = repository.load_snapshot()
    except (OSError, ValueError) as exc:
        st.error(f"Unable to load configuration: {exc}")
        st.stop()
        return

    definitions = list(repository.definitions.values())
    if "vrp_snapshot" not in st.session_state:
        st.session_state["vrp_snapshot"] = latest
    store, revision = st.session_state["vrp_snapshot"]
    epoch = st.session_state.get("vrp_epoch", 0)

    message = st.session_state.pop("vrp_flash", None)
    if message:
        st.success(message)
    if revision != latest[1]:
        st.warning("Stored configuration has changed. This session is showing an older snapshot.")

    with st.sidebar:
        st.header("Controls")
        st.info("Fictional demo data. Editor names are labels, not authenticated identities.")
        actor = st.text_input("Editor name", value="demo-user", key="vrp_actor")
        regions = {region.id: region for region in store.regions}
        region_id = st.selectbox(
            "Region",
            list(regions),
            format_func=lambda key: f"{regions[key].name} ({key})",
            key="vrp_region",
        )
        st.caption(f"Loaded snapshot: {revision[:12]}")
        if st.button("Reload latest configuration", key="vrp_reload", width="stretch"):
            refresh()
        st.caption("Reloading or saving discards other unsaved drafts.")
        st.divider()
        confirmed = st.checkbox(
            "Confirm reset of all demo data and history", key=widget_key(epoch, "confirm-reset")
        )
        if st.button("Reset demo data", key="vrp_reset", disabled=not confirmed, width="stretch"):
            try:
                repository.reset(expected_revision=revision)
            except (OSError, ValueError) as exc:
                report_save_error(exc)
            else:
                refresh("Demo data restored. All local history was cleared.")

    region = regions[region_id]
    overview_tab, region_tab, hub_tab, history_tab = st.tabs(
        ["Overview", "Edit region", "Edit hub", "History"]
    )
    hubs = {hub.id: hub for hub in region.hubs}

    with overview_tab:
        metric_1, metric_2, metric_3 = st.columns(3)
        metric_1.metric("Region", region.name)
        metric_2.metric("Effective hour (metadata)", f"{region.effective_hour:02d}:00")
        metric_3.metric("Hubs", len(hubs))
        st.subheader("Saved region parameters")
        st.dataframe(parameter_rows(definitions, region), width="stretch", hide_index=True)
        selected_hub = st.selectbox(
            "Hub details",
            [None, *hubs],
            format_func=lambda key: "None" if key is None else f"{hubs[key].name} ({key})",
            key=widget_key(0, "overview-hub", region.id),
        )
        if selected_hub is not None:
            hub = hubs[selected_hub]
            st.subheader(f"Effective parameters — {hub.name}")
            st.caption(f"{len(hub.overrides)} explicit overrides; remaining values are inherited.")
            st.dataframe(parameter_rows(definitions, region, hub), width="stretch", hide_index=True)
        st.download_button(
            "Download region snapshot",
            data=json.dumps(region_snapshot(region), indent=2, allow_nan=False),
            file_name=f"{region.id}-parameters.json",
            mime="application/json",
        )

    with region_tab:
        st.subheader(f"Edit defaults for {region.name}")
        st.caption("Changes are drafts until saved. Switching targets can discard unsaved inputs.")
        values = render_region_inputs(definitions, region, epoch)
        changed = sum(values[key] != region.parameters[key] for key in values)
        st.caption(f"Pending parameter changes: {changed}")
        if st.button("Save region changes", key="vrp_save_region", type="primary"):
            try:
                count = repository.update_region(
                    region.id, values, actor.strip(), expected_revision=revision
                )
            except (OSError, ValueError, KeyError) as exc:
                report_save_error(exc)
            else:
                if count:
                    refresh(f"Saved {count} parameter change(s).")
                else:
                    st.info("No changes detected")

    with hub_tab:
        if not hubs:
            st.info("This region has no hubs")
        else:
            hub_id = st.selectbox(
                "Hub",
                list(hubs),
                format_func=lambda key: f"{hubs[key].name} ({key})",
                key=widget_key(0, "edit-hub", region.id),
            )
            hub = hubs[hub_id]
            st.caption("Only checked overrides are stored. Other values inherit region defaults.")
            st.caption("Changes are drafts until saved. Switching targets can discard them.")
            overrides = render_hub_inputs(definitions, region, hub, epoch)
            changed = sum(
                overrides.get(key) != hub.overrides.get(key)
                for key in overrides.keys() | hub.overrides.keys()
            )
            st.caption(f"Explicit draft overrides: {len(overrides)} · Pending changes: {changed}")
            if st.button("Save hub overrides", key="vrp_save_hub", type="primary"):
                try:
                    count = repository.update_hub(
                        region.id, hub.id, overrides, actor.strip(), expected_revision=revision
                    )
                except (OSError, ValueError, KeyError) as exc:
                    report_save_error(exc)
                else:
                    if count:
                        refresh(f"Saved {count} override change(s).")
                    else:
                        st.info("No changes detected")

    with history_tab:
        rows = [event.model_dump() for event in store.history if event.region_id == region.id]
        scope = st.selectbox("Scope", ["All", "region", "hub"], key="vrp_history_scope")
        if scope != "All":
            rows = [row for row in rows if row["scope"] == scope]
        st.caption("Hub history records stored override values, not effective inherited values.")
        if rows:
            st.dataframe(rows, width="stretch", hide_index=True)
            st.download_button(
                "Download history as CSV",
                data=history_csv(rows),
                file_name=f"{region.id}-history.csv",
                mime="text/csv",
            )
        else:
            st.info("No changes have been recorded for this region and scope")


if __name__ == "__main__":
    main()
