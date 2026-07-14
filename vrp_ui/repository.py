import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from vrp_ui.models import AppData, ChangeEvent, ParameterDefinition, Region


class JsonRepository:
    def __init__(self, data_path: Path, seed_path: Path) -> None:
        self.data_path = data_path
        self.seed_path = seed_path
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.data_path.exists():
            shutil.copyfile(self.seed_path, self.data_path)

    def load(self) -> AppData:
        with self.data_path.open(encoding="utf-8") as file:
            return AppData.model_validate(json.load(file))

    def get_region(self, region_id: str) -> Region:
        store = self.load()
        for region in store.regions:
            if region.id == region_id:
                return region
        raise KeyError(f"Unknown region: {region_id}")

    def update_region(
        self,
        region_id: str,
        values: dict[str, float],
        actor: str,
    ) -> int:
        store = self.load()
        region = self._find_region(store, region_id)
        events = self._build_events(
            actor=actor,
            region=region,
            scope="region",
            target_id=region.id,
            target_name=region.name,
            old_values=region.parameters,
            new_values=values,
        )
        if not events:
            return 0

        region.parameters = values
        store.history = events + store.history
        self._save(store)
        return len(events)

    def update_hub(
        self,
        region_id: str,
        hub_id: str,
        overrides: dict[str, float],
        actor: str,
    ) -> int:
        store = self.load()
        region = self._find_region(store, region_id)
        hub = next((item for item in region.hubs if item.id == hub_id), None)
        if hub is None:
            raise KeyError(f"Unknown hub: {hub_id}")

        events = self._build_events(
            actor=actor,
            region=region,
            scope="hub",
            target_id=hub.id,
            target_name=hub.name,
            old_values=hub.overrides,
            new_values=overrides,
        )
        if not events:
            return 0

        hub.overrides = overrides
        store.history = events + store.history
        self._save(store)
        return len(events)

    def reset(self) -> None:
        shutil.copyfile(self.seed_path, self.data_path)

    def _save(self, store: AppData) -> None:
        payload = store.model_dump(mode="json")
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.data_path.parent,
            delete=False,
        ) as file:
            json.dump(payload, file, indent=2)
            file.write("\n")
            temp_path = Path(file.name)
        temp_path.replace(self.data_path)

    @staticmethod
    def _find_region(store: AppData, region_id: str) -> Region:
        for region in store.regions:
            if region.id == region_id:
                return region
        raise KeyError(f"Unknown region: {region_id}")

    @staticmethod
    def _build_events(
        *,
        actor: str,
        region: Region,
        scope: str,
        target_id: str,
        target_name: str,
        old_values: dict[str, float],
        new_values: dict[str, float],
    ) -> list[ChangeEvent]:
        now = datetime.now(UTC).isoformat()
        events: list[ChangeEvent] = []
        for key in sorted(set(old_values) | set(new_values)):
            old_value = old_values.get(key)
            new_value = new_values.get(key)
            if old_value == new_value:
                continue
            events.append(
                ChangeEvent(
                    timestamp=now,
                    actor=actor or "local-user",
                    region_id=region.id,
                    region_name=region.name,
                    scope=scope,
                    target_id=target_id,
                    target_name=target_name,
                    parameter=key,
                    old_value=old_value,
                    new_value=new_value,
                )
            )
        return events


def load_definitions(path: Path) -> list[ParameterDefinition]:
    with path.open(encoding="utf-8") as file:
        values = json.load(file)
    return [ParameterDefinition.model_validate(item) for item in values]
