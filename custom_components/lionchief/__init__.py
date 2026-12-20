"""Lionel LionChief Bluetooth engines."""

from __future__ import annotations

import logging

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .train import LionChiefTrain

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
]

OPT_KEEP_CONNECTED = "keep_connected"

type LionChiefConfigEntry = ConfigEntry[LionChiefTrain]


async def async_setup_entry(hass: HomeAssistant, entry: LionChiefConfigEntry) -> bool:
    """Set up one engine.

    The engine is often powered off, so setup never waits for it. Home
    Assistant connects the moment the engine starts advertising, as long as
    "Keep connected" is on. That stops the engine's pairing beep.
    """
    address: str = entry.data[CONF_ADDRESS]
    train = LionChiefTrain(
        hass,
        address,
        entry.title,
        keep_connected=entry.options.get(OPT_KEEP_CONNECTED, True),
    )
    entry.runtime_data = train

    if ble_device := bluetooth.async_ble_device_from_address(
        hass, address, connectable=True
    ):
        train.set_ble_device(ble_device)

    async def _auto_connect() -> None:
        try:
            await train.async_connect()
        except HomeAssistantError as err:
            # The next advertisement tries again.
            _LOGGER.debug("Auto-connect to %s failed: %s", train.name, err)

    @callback
    def _on_advertisement(
        service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        train.set_ble_device(service_info.device)
        if train.keep_connected and not train.connected and not train.connecting:
            entry.async_create_background_task(
                hass, _auto_connect(), f"lionchief_connect_{address}"
            )

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _on_advertisement,
            BluetoothCallbackMatcher(address=address, connectable=True),
            BluetoothScanningMode.ACTIVE,
        )
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if train.keep_connected and ble_device is not None:
        entry.async_create_background_task(
            hass, _auto_connect(), f"lionchief_connect_{address}"
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LionChiefConfigEntry) -> bool:
    """Unload and release the engine."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_disconnect()
    return unloaded


@callback
def async_set_keep_connected(
    hass: HomeAssistant, entry: LionChiefConfigEntry, keep: bool
) -> None:
    """Save the Keep connected choice so it survives restarts."""
    entry.runtime_data.keep_connected = keep
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, OPT_KEEP_CONNECTED: keep}
    )
