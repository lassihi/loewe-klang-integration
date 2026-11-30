"""Diagnostic sensors for a Loewe klang speaker: firmware and Play-Fi state."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LoeweConfigEntry, LoeweCoordinator, LoeweState


@dataclass(frozen=True, kw_only=True)
class LoeweSensorDescription(SensorEntityDescription):
    """Describes a sensor and how to read it from the state."""

    value_fn: Callable[[LoeweState], str | None]


SENSORS: tuple[LoeweSensorDescription, ...] = (
    LoeweSensorDescription(
        key="playfi_firmware",
        translation_key="playfi_firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.firmware.playfi,
    ),
    LoeweSensorDescription(
        key="cast_firmware",
        translation_key="cast_firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.firmware.cast,
    ),
    # available, paired (holds a session, also for Spotify Connect), linked
    # (member of another speaker's session) or updating.
    LoeweSensorDescription(
        key="playfi_session",
        translation_key="playfi_session",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.session,
    ),
    LoeweSensorDescription(
        key="line_input",
        translation_key="line_input",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.line_input,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LoeweConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_entities(LoeweSensor(entry, desc) for desc in SENSORS)


class LoeweSensor(CoordinatorEntity[LoeweCoordinator], SensorEntity):
    """A diagnostic sensor reading one value from the coordinator state."""

    _attr_has_entity_name = True
    entity_description: LoeweSensorDescription

    def __init__(
        self, entry: LoeweConfigEntry, description: LoeweSensorDescription
    ) -> None:
        super().__init__(entry.runtime_data.coordinator)
        self.entity_description = description
        dev = entry.runtime_data.device
        self._attr_unique_id = f"{dev.udn}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, dev.udn)}, name=dev.name
        )

    @property
    def native_value(self) -> str | None:
        return self.entity_description.value_fn(self.coordinator.data)
