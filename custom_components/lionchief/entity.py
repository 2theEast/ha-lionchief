"""Base entity for a LionChief engine."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DEFAULT_MODEL, DOMAIN, MANUFACTURER
from .train import LionChiefTrain


class LionChiefEntity(Entity):
    """Shared device info, naming and state updates."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # The engine reports nothing back; states are what HA last sent.
    _attr_assumed_state = True

    def __init__(self, train: LionChiefTrain, key: str) -> None:
        """Tie the entity to its engine."""
        self.train = train
        self._attr_translation_key = key
        self._attr_unique_id = f"{train.address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, train.address)},
            connections={(CONNECTION_BLUETOOTH, train.address)},
            manufacturer=MANUFACTURER,
            model=DEFAULT_MODEL,
            name=train.name,
        )

    @property
    def available(self) -> bool:
        """Controls work only while connected."""
        return self.train.connected

    async def async_added_to_hass(self) -> None:
        """Follow the engine's state."""
        self.async_on_remove(self.train.async_add_listener(self.async_write_ha_state))
