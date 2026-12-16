"""Pure configuration resolution and export helpers."""

import csv
import io

from vrp_ui.models import Hub, Region


def effective_parameters(region: Region, hub: Hub) -> dict[str, float]:
    """Resolve inherited defaults without mutating either configuration."""
    return {**region.parameters, **hub.overrides}


def region_snapshot(region: Region) -> dict[str, object]:
    return {
        "id": region.id,
        "name": region.name,
        "effective_hour": region.effective_hour,
        "parameters": dict(region.parameters),
        "hubs": [
            {
                "id": hub.id,
                "name": hub.name,
                "overrides": dict(hub.overrides),
                "effective_parameters": effective_parameters(region, hub),
            }
            for hub in region.hubs
        ],
    }


def _csv_cell(value: object) -> object:
    """Neutralize common spreadsheet formula prefixes in exported strings."""
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n"))
        or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
    ):
        return "'" + value
    return value


def history_csv(rows: list[dict[str, object]]) -> str:
    if not rows:
        return ""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows({key: _csv_cell(value) for key, value in row.items()} for row in rows)
    return buffer.getvalue()
