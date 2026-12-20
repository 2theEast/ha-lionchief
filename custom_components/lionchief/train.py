"""Bluetooth connection and command protocol for a LionChief engine."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CMD_BELL,
    CMD_DIRECTION,
    CMD_DISCONNECT,
    CMD_HORN,
    CMD_LIGHTS,
    CMD_SPEECH,
    CMD_SPEED,
    DIRECTION_FORWARD,
    DIRECTION_REVERSE,
    DOMAIN,
    MAX_SPEED,
    WRITE_CHAR_UUID,
)

_LOGGER = logging.getLogger(__name__)


def build_command(command: int, *args: int) -> bytes:
    """Build a LionChief packet: 0x00, command, args, checksum.

    The checksum makes command + args + checksum sum to 0 mod 256.
    """
    values = [command, *args]
    if any(not 0 <= v <= 0xFF for v in values):
        raise ValueError(f"Byte out of range in {values}")
    checksum = (-sum(values)) & 0xFF
    return bytes([0x00, *values, checksum])


class LionChiefTrain:
    """One LionChief engine: holds the connection and the last sent state.

    The engine sends nothing back, so speed, direction, bell and lights are
    what Home Assistant last told it. They reset when the engine reconnects,
    because the engine itself starts stopped and facing forward.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        keep_connected: bool,
    ) -> None:
        """Set up the train object. Nothing connects until asked."""
        self.hass = hass
        self.address = address
        self.name = name
        self.keep_connected = keep_connected

        self._ble_device: BLEDevice | None = None
        self._client: BleakClient | None = None
        self._connect_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._expected_disconnect = False

        self.speed = 0
        self.direction = DIRECTION_FORWARD
        self.bell = False
        self.lights = True

    # ----- state listeners -------------------------------------------------

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        """Register an entity update callback. Returns the remover."""
        self._listeners.append(update)

        def _remove() -> None:
            self._listeners.remove(update)

        return _remove

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # ----- connection ------------------------------------------------------

    @property
    def connected(self) -> bool:
        """Return True when a Bluetooth connection is open."""
        return self._client is not None and self._client.is_connected

    @property
    def connecting(self) -> bool:
        """Return True while a connection attempt is running."""
        return self._connect_lock.locked()

    @callback
    def set_ble_device(self, ble_device: BLEDevice) -> None:
        """Store the newest BLEDevice from an advertisement."""
        self._ble_device = ble_device

    async def async_connect(self) -> None:
        """Open the connection if it is not already open."""
        async with self._connect_lock:
            if self.connected:
                return
            if self._ble_device is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="not_in_range",
                    translation_placeholders={"name": self.name},
                )
            _LOGGER.debug("Connecting to %s (%s)", self.name, self.address)
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    self._ble_device,
                    self.name,
                    disconnected_callback=self._on_disconnected,
                    ble_device_callback=lambda: self._ble_device,
                    max_attempts=3,
                )
            except (BleakError, TimeoutError) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="connect_failed",
                    translation_placeholders={"name": self.name, "error": str(err)},
                ) from err
            self._client = client
            self._expected_disconnect = False
            # A freshly connected engine is stopped and facing forward.
            self.speed = 0
            self.direction = DIRECTION_FORWARD
            self.bell = False
            self.lights = True
            _LOGGER.info("Connected to %s", self.name)
        self._notify()

    async def async_disconnect(self) -> None:
        """Release the engine so another controller (the Cab3 app) can pair."""
        client = self._client
        if client is None:
            return
        self._expected_disconnect = True
        if client.is_connected:
            try:
                async with self._write_lock:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, build_command(CMD_DISCONNECT, 0, 0)
                    )
            except BleakError as err:
                _LOGGER.debug("Disconnect command to %s failed: %s", self.name, err)
            try:
                await client.disconnect()
            except BleakError as err:
                _LOGGER.debug("Disconnect from %s failed: %s", self.name, err)
        self._client = None
        self._notify()

    def _on_disconnected(self, client: BleakClient) -> None:
        """Bleak callback: runs when the link drops for any reason."""
        if client is not self._client:
            return
        if not self._expected_disconnect:
            _LOGGER.info("%s disconnected (power off or out of range)", self.name)
        self._client = None
        self.hass.loop.call_soon_threadsafe(self._notify)

    # ----- commands --------------------------------------------------------

    async def _async_send(self, command: int, *args: int) -> None:
        if not self.connected:
            await self.async_connect()
        client = self._client
        if client is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_connected",
                translation_placeholders={"name": self.name},
            )
        packet = build_command(command, *args)
        _LOGGER.debug("%s <- %s", self.name, packet.hex())
        try:
            async with self._write_lock:
                await client.write_gatt_char(WRITE_CHAR_UUID, packet)
        except BleakError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"name": self.name, "error": str(err)},
            ) from err

    async def async_set_speed(self, speed: int) -> None:
        """Set throttle, 0 to 31."""
        speed = max(0, min(MAX_SPEED, int(speed)))
        await self._async_send(CMD_SPEED, speed)
        self.speed = speed
        self._notify()

    async def async_set_direction(self, direction: str) -> None:
        """Set forward or reverse."""
        value = 0x02 if direction == DIRECTION_REVERSE else 0x01
        await self._async_send(CMD_DIRECTION, value)
        self.direction = DIRECTION_REVERSE if value == 0x02 else DIRECTION_FORWARD
        self._notify()

    async def async_set_bell(self, on: bool) -> None:
        """Ring or stop the bell."""
        await self._async_send(CMD_BELL, 1 if on else 0)
        self.bell = on
        self._notify()

    async def async_set_lights(self, on: bool) -> None:
        """Turn the headlight on or off."""
        await self._async_send(CMD_LIGHTS, 1 if on else 0)
        self.lights = on
        self._notify()

    async def async_horn(self, seconds: float) -> None:
        """Blow the horn or whistle for a set time."""
        await self._async_send(CMD_HORN, 1)
        try:
            await asyncio.sleep(seconds)
        finally:
            await self._async_send(CMD_HORN, 0)

    async def async_announce(self) -> None:
        """Play a random announcement."""
        await self._async_send(CMD_SPEECH, 0, 0)
