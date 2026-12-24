"""Switches: Keep connected, bell, headlight, smoke."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import LionChiefConfigEntry, async_set_keep_connected
from .entity import LionChiefEntity
from .train import LionChiefTrain


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LionChiefConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches."""
    train = entry.runtime_data
    async_add_entities(
        [
            KeepConnectedSwitch(train, entry),
            BellSwitch(train),
            LightsSwitch(train),
            SmokeSwitch(train),
        ]
    )


class KeepConnectedSwitch(LionChiefEntity, SwitchEntity):
    """On: HA holds the engine and reconnects whenever it powers up.

    Off: HA releases the engine so the Cab3 app can pair with it.
    """

    _attr_assumed_state = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, train: LionChiefTrain, entry: LionChiefConfigEntry) -> None:
        """Set up the switch."""
        super().__init__(train, "keep_connected")
        self._entry = entry

    @property
    def available(self) -> bool:
        """Always usable, even when the engine is off."""
        return True

    @property
    def is_on(self) -> bool:
        """Return the saved choice."""
        return self.train.keep_connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Show whether a link is open right now."""
        return {"connected": self.train.connected}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Hold the engine; connect now if it is advertising."""
        async_set_keep_connected(self.hass, self._entry, True)
        self.async_write_ha_state()
        try:
            await self.train.async_connect()
        except HomeAssistantError:
            self.train.async_start_reconnect()
            raise

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Release the engine for the phone app."""
        async_set_keep_connected(self.hass, self._entry, False)
        await self.train.async_disconnect()
        self.async_write_ha_state()


class BellSwitch(LionChiefEntity, SwitchEntity):
    """Bell ringing on or off."""

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the switch."""
        super().__init__(train, "bell")

    @property
    def is_on(self) -> bool:
        """Return the last bell state sent."""
        return self.train.bell

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the bell."""
        await self.train.async_set_bell(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the bell."""
        await self.train.async_set_bell(False)


class LightsSwitch(LionChiefEntity, SwitchEntity):
    """Headlight on or off."""

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the switch."""
        super().__init__(train, "lights")

    @property
    def is_on(self) -> bool:
        """Return the last headlight state sent."""
        return self.train.lights

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Headlight on."""
        await self.train.async_set_lights(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Headlight off."""
        await self.train.async_set_lights(False)


class SmokeSwitch(LionChiefEntity, SwitchEntity, RestoreEntity):
    """Smoke unit. "Off" is sent again each time the engine connects."""

    def __init__(self, train: LionChiefTrain) -> None:
        """Set up the switch."""
        super().__init__(train, "smoke")

    @property
    def available(self) -> bool:
        """A setting: usable even when the engine is off."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last choice."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state == STATE_OFF:
            await self.train.async_set_smoke(False)

    @property
    def is_on(self) -> bool:
        """Return the chosen smoke state."""
        return self.train.smoke

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Smoke on."""
        await self.train.async_set_smoke(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Smoke off."""
        await self.train.async_set_smoke(False)
