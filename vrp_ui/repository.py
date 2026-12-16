import fcntl
import hashlib
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from vrp_ui.models import (
    AppData,
    ChangeEvent,
    ParameterDefinition,
    Region,
    validate_number,
)


class StaleConfigurationError(ValueError):
    """The submitted configuration was based on an outdated snapshot."""


class JsonRepository:
    def __init__(
        self,
        data_path: Path,
        seed_path: Path,
        definitions_path: Path | None = None,
    ) -> None:
        self.data_path = data_path.resolve()
        self.seed_path = seed_path.resolve()
        definitions_path = (
            definitions_path
            if definitions_path is not None
            else seed_path.with_name("parameter_definitions.json")
        ).resolve()

        if self.data_path == self.seed_path:
            raise ValueError("Runtime storage must not overwrite the seed")
        if self.data_path == definitions_path:
            raise ValueError("Runtime storage must not overwrite parameter definitions")

        self.definitions = {
            definition.key: definition for definition in load_definitions(definitions_path)
        }
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.data_path.with_name(self.data_path.name + ".lock")
        if self.lock_path in {self.seed_path, definitions_path}:
            raise ValueError("Runtime lock path must not overlap immutable data")

        with self._transaction():
            if not self.data_path.exists():
                self._save(self._read_store(self.seed_path))

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Serialize writers on a local Linux filesystem using a stable sidecar lock."""
        # Never delete the lock file: another writer may already have it open.
        with self.lock_path.open("a+b") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def load(self) -> AppData:
        # Readers see either the old or the new complete file after atomic replacement.
        return self._read_store(self.data_path)

    def load_snapshot(self) -> tuple[AppData, str]:
        """Return a configuration and its revision from the same read."""
        store = self.load()
        return store, self._revision(store)

    @staticmethod
    def _revision(store: AppData) -> str:
        payload = json.dumps(
            store.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _check_revision(self, store: AppData, expected_revision: str | None) -> None:
        if expected_revision is not None and expected_revision != self._revision(store):
            raise StaleConfigurationError(
                "Configuration changed since it was loaded. Reload before saving."
            )

    def _read_store(self, path: Path) -> AppData:
        with path.open(encoding="utf-8") as file:
            store = AppData.model_validate(json.load(file))
        self._validate_store(store)
        return store

    def _validate_values(
        self,
        values: dict[str, float],
        *,
        complete: bool,
    ) -> dict[str, float]:
        if not isinstance(values, dict):
            raise ValueError("Expected a parameter dictionary")
        if any(not isinstance(key, str) for key in values):
            raise ValueError("Parameter keys must be strings")

        supplied = set(values)
        known = set(self.definitions)
        unknown = supplied - known
        if unknown:
            raise ValueError(f"Unknown parameters: {', '.join(sorted(unknown))}")
        missing = known - supplied
        if complete and missing:
            raise ValueError(f"Missing parameters: {', '.join(sorted(missing))}")

        validated = {}
        for key, raw_value in values.items():
            definition = self.definitions[key]
            try:
                value = validate_number(raw_value)
            except ValueError as exc:
                raise ValueError(f"{key}: {exc}") from exc
            if not definition.minimum <= value <= definition.maximum:
                raise ValueError(
                    f"{key} must be between {definition.minimum} and {definition.maximum}"
                )
            validated[key] = value
        return validated

    def _validate_store(self, store: AppData) -> None:
        for region in store.regions:
            self._validate_values(region.parameters, complete=True)
            for hub in region.hubs:
                self._validate_values(hub.overrides, complete=False)

    def get_region(self, region_id: str) -> Region:
        return self._find_region(self.load(), region_id)

    def update_region(
        self,
        region_id: str,
        values: dict[str, float],
        actor: str,
        *,
        expected_revision: str | None = None,
    ) -> int:
        values = self._validate_values(values, complete=True)
        with self._transaction():
            store = self.load()
            self._check_revision(store, expected_revision)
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
        *,
        expected_revision: str | None = None,
    ) -> int:
        overrides = self._validate_values(overrides, complete=False)
        with self._transaction():
            store = self.load()
            self._check_revision(store, expected_revision)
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

    def reset(self, *, expected_revision: str | None = None) -> None:
        with self._transaction():
            if expected_revision is not None:
                self._check_revision(self.load(), expected_revision)
            self._save(self._read_store(self.seed_path))

    def _save(self, store: AppData) -> None:
        # Revalidate after in-memory mutations before publishing the replacement.
        store = AppData.model_validate(store.model_dump(mode="python"))
        self._validate_store(store)
        payload = store.model_dump(mode="json")
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.data_path.parent,
                prefix=f".{self.data_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temp_path = Path(file.name)
                json.dump(payload, file, indent=2, allow_nan=False)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            temp_path.replace(self.data_path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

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
    if not isinstance(values, list) or not values:
        raise ValueError("Parameter definitions must be a nonempty list")
    definitions = [ParameterDefinition.model_validate(item) for item in values]
    keys = [definition.key for definition in definitions]
    if any(not key.strip() for key in keys):
        raise ValueError("Parameter definition keys must not be empty")
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate parameter definition keys")
    return definitions
