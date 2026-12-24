"""Bluetooth connection and command protocol for a LionChief engine."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CMD_BELL,
    CMD_DIRECTION,
    CMD_DISCONNECT,
    CMD_EFFECT_VOLUME,
    CMD_HORN,
    CMD_LIGHTS,
    CMD_MASTER_VOLUME,
    CMD_SMOKE,
    CMD_SPEECH,
    CMD_SPEED,
    DIRECTION_FORWARD,
    DIRECTION_REVERSE,
    DOMAIN,
    MAX_ANNOUNCEMENT_LINE,
    MAX_PITCH,
    MAX_SPEED,
    MAX_VOLUME_LEVEL,
    MOMENTUM_OFF,
    MOMENTUM_SECONDS,
    RECONNECT_INTERVAL_SECONDS,
    RECONNECT_WINDOW_SECONDS,
    SERVICE_UUID,
    SOUND_IDS,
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


def volume_level(percent: float) -> int:
    """Convert 0-100 % to the engine's 0-7 steps.

    Anything above 0 % stays audible: it never rounds down to silent.
    """
    if percent <= 0:
        return 0
    return max(1, min(MAX_VOLUME_LEVEL, round(percent * MAX_VOLUME_LEVEL / 100)))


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
        self._write_char: BleakGATTCharacteristic | str = WRITE_CHAR_UUID
        self._reconnect_task: asyncio.Task | None = None
        self._ramp_task: asyncio.Task | None = None

        self.speed = 0
        self.direction = DIRECTION_FORWARD
        self.bell = False
        self.lights = True
        # Which saying the Announcement button plays; 0 = engine picks at random.
        self.announcement_line = 0
        # Overall volume in %. None = never set, so the engine keeps its own.
        self.volume: int | None = None
        # Volume (%) and pitch (-2 to 2) per sound. Missing = never set.
        self.sound_volumes: dict[str, int] = {}
        self.sound_pitches: dict[str, int] = {}
        # Smoke is on when the engine powers up, so only "off" is re-sent.
        self.smoke = True
        # Home Assistant never sends a speed above this.
        self.speed_limit = MAX_SPEED
        self.momentum = MOMENTUM_OFF
        self.target_speed = 0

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
            write_char = self._resolve_write_char(client)
            if write_char is None:
                # Possibly a stale or partial service cache: drop it and retry next time.
                _LOGGER.warning(
                    "%s: no writable command characteristic found; clearing the "
                    "service cache. Services seen: %s",
                    self.name,
                    self._describe_services(client),
                )
                try:
                    await client.clear_cache()
                except (BleakError, AttributeError) as err:
                    _LOGGER.debug("Clearing cache failed: %s", err)
                self._expected_disconnect = True
                await client.disconnect()
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="no_command_channel",
                    translation_placeholders={"name": self.name},
                )
            self._write_char = write_char
            self._client = client
            self._expected_disconnect = False
            await self._async_subscribe_status(client)
            # A freshly connected engine is stopped and facing forward.
            self.speed = 0
            self.target_speed = 0
            self.direction = DIRECTION_FORWARD
            self.bell = False
            self.lights = True
            _LOGGER.info("Connected to %s", self.name)
        await self._async_apply_settings()
        self._notify()

    async def async_disconnect(self) -> None:
        """Release the engine so another controller (the Cab3 app) can pair."""
        self._cancel_ramp()
        if self._reconnect_task is not None and not self._reconnect_task.done():
            self._reconnect_task.cancel()
        client = self._client
        if client is None:
            return
        self._expected_disconnect = True
        if client.is_connected:
            try:
                async with self._write_lock:
                    await client.write_gatt_char(
                        self._write_char, build_command(CMD_DISCONNECT, 0, 0)
                    )
            except BleakError as err:
                _LOGGER.debug("Disconnect command to %s failed: %s", self.name, err)
            try:
                await client.disconnect()
            except BleakError as err:
                _LOGGER.debug("Disconnect from %s failed: %s", self.name, err)
        self._client = None
        self._notify()

    @staticmethod
    def _describe_services(client: BleakClient) -> str:
        parts = []
        for service in client.services:
            chars = ", ".join(
                f"{c.uuid}[{'/'.join(c.properties)}]" for c in service.characteristics
            )
            parts.append(f"{service.uuid}: {chars}")
        return " | ".join(parts) or "none"

    def _resolve_write_char(self, client: BleakClient) -> BleakGATTCharacteristic | None:
        """Find the command characteristic.

        Prefer the published UUID; otherwise take the first writable
        characteristic in the LionChief service.
        """
        _LOGGER.debug("%s services: %s", self.name, self._describe_services(client))
        if char := client.services.get_characteristic(WRITE_CHAR_UUID):
            return char
        service = client.services.get_service(SERVICE_UUID)
        if service is None:
            return None
        for char in service.characteristics:
            if {"write", "write-without-response"} & set(char.properties):
                _LOGGER.info(
                    "%s: using command characteristic %s", self.name, char.uuid
                )
                return char
        return None

    async def _async_subscribe_status(self, client: BleakClient) -> None:
        """Subscribe to the engine's status characteristic, as the Lionel app does."""
        service = client.services.get_service(SERVICE_UUID)
        if service is None:
            return
        for char in service.characteristics:
            if "notify" in char.properties:
                try:
                    await client.start_notify(char, self._on_status)
                    _LOGGER.debug("%s: subscribed to status %s", self.name, char.uuid)
                except (BleakError, TimeoutError) as err:
                    _LOGGER.debug("%s: status subscribe failed: %s", self.name, err)
                return

    def _on_status(self, _char: BleakGATTCharacteristic, data: bytearray) -> None:
        _LOGGER.debug("%s -> %s", self.name, bytes(data).hex())

    def _on_disconnected(self, client: BleakClient) -> None:
        """Bleak callback: runs when the link drops for any reason."""
        if client is not self._client:
            return
        self._client = None
        expected = self._expected_disconnect
        if not expected:
            _LOGGER.info("%s disconnected (power off or out of range)", self.name)
        self.hass.loop.call_soon_threadsafe(self._after_disconnect, expected)

    @callback
    def _after_disconnect(self, expected: bool) -> None:
        self._notify()
        if not expected and self.keep_connected:
            self.async_start_reconnect()

    @callback
    def async_start_reconnect(self) -> None:
        """Keep trying to connect for a while.

        After a dropped link the engine re-advertises with the same data,
        which Home Assistant does not pass on as a new advertisement, so the
        normal discovery path never fires. Retry directly instead.
        """
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        self._reconnect_task = self.hass.async_create_background_task(
            self._async_reconnect_loop(), f"lionchief_reconnect_{self.address}"
        )

    async def _async_reconnect_loop(self) -> None:
        deadline = self.hass.loop.time() + RECONNECT_WINDOW_SECONDS
        while (
            self.keep_connected
            and not self.connected
            and self.hass.loop.time() < deadline
        ):
            await asyncio.sleep(RECONNECT_INTERVAL_SECONDS)
            if not self.keep_connected or self.connected:
                return
            if ble_device := bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            ):
                self._ble_device = ble_device
            try:
                await self.async_connect()
            except HomeAssistantError as err:
                _LOGGER.debug("%s: reconnect attempt failed: %s", self.name, err)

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
                await client.write_gatt_char(self._write_char, packet)
        except BleakError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"name": self.name, "error": str(err)},
            ) from err

    async def async_set_speed(self, speed: int) -> None:
        """Set throttle, 0 to 31, easing there if momentum is on.

        With momentum the change runs in the background and this returns at
        once; the Speed entity follows each step.
        """
        speed = max(0, min(self.speed_limit, int(speed)))
        self._cancel_ramp()
        self.target_speed = speed
        seconds = MOMENTUM_SECONDS.get(self.momentum, 0)
        if seconds <= 0 or speed == self.speed:
            await self._async_send_speed(speed)
            return
        if not self.connected:
            await self.async_connect()
        self._ramp_task = self.hass.async_create_background_task(
            self._async_ramp(speed, seconds / MAX_SPEED),
            f"lionchief_ramp_{self.address}",
        )

    async def async_stop(self) -> None:
        """Stop at once, ignoring momentum."""
        self._cancel_ramp()
        self.target_speed = 0
        await self._async_send_speed(0)

    async def _async_send_speed(self, speed: int) -> None:
        await self._async_send(CMD_SPEED, speed)
        self.speed = speed
        self._notify()

    async def _async_ramp(self, target: int, step_seconds: float) -> None:
        try:
            while self.speed != target:
                step = 1 if target > self.speed else -1
                await self._async_send_speed(self.speed + step)
                if self.speed != target:
                    await asyncio.sleep(step_seconds)
        except HomeAssistantError as err:
            _LOGGER.debug("%s: momentum ramp stopped: %s", self.name, err)

    def _cancel_ramp(self) -> None:
        if self._ramp_task is not None and not self._ramp_task.done():
            self._ramp_task.cancel()
        self._ramp_task = None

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

    async def async_set_volume(self, percent: int) -> None:
        """Set the overall volume, 0 to 100 %.

        With the engine off this only stores the value; it is sent on the
        next connect.
        """
        self.volume = max(0, min(100, int(percent)))
        if self.connected:
            await self._async_send(CMD_MASTER_VOLUME, volume_level(self.volume))
        self._notify()

    async def async_set_sound_volume(self, sound: str, percent: int) -> None:
        """Set the volume of one sound, 0 to 100 %. Stored while the engine is off."""
        self.sound_volumes[sound] = max(0, min(100, int(percent)))
        if self.connected:
            await self._async_send_sound(sound)
        self._notify()

    async def async_set_sound_pitch(self, sound: str, pitch: int) -> None:
        """Shift the pitch of one sound. Stored while the engine is off."""
        self.sound_pitches[sound] = max(-MAX_PITCH, min(MAX_PITCH, int(pitch)))
        if self.connected:
            await self._async_send_sound(sound)
        self._notify()

    async def _async_send_sound(self, sound: str) -> None:
        """Send a sound's volume, plus its pitch if one was chosen.

        Both travel in one packet, so a pitch without a volume goes out at
        full volume, which is what the engine starts with.
        """
        args = [SOUND_IDS[sound], volume_level(self.sound_volumes.get(sound, 100))]
        if (pitch := self.sound_pitches.get(sound)) is not None:
            args.append(pitch & 0xFF)
        await self._async_send(CMD_EFFECT_VOLUME, *args)

    async def async_set_smoke(self, on: bool) -> None:
        """Turn the smoke unit on or off. Stored while the engine is off."""
        self.smoke = on
        if self.connected:
            await self._async_send(CMD_SMOKE, 1 if on else 0)
        self._notify()

    async def async_set_speed_limit(self, limit: int) -> None:
        """Cap the speed; slows the train if it is going faster."""
        self.speed_limit = max(1, min(MAX_SPEED, int(limit)))
        if self.connected and max(self.speed, self.target_speed) > self.speed_limit:
            await self.async_set_speed(self.speed_limit)
        self._notify()

    async def _async_apply_settings(self) -> None:
        """Send the stored settings to a freshly connected engine."""
        if not self.connected:
            return
        try:
            if self.volume is not None:
                await self._async_send(CMD_MASTER_VOLUME, volume_level(self.volume))
            for sound in SOUND_IDS:
                if sound in self.sound_volumes or sound in self.sound_pitches:
                    await self._async_send_sound(sound)
            if not self.smoke:
                await self._async_send(CMD_SMOKE, 0)
        except HomeAssistantError as err:
            _LOGGER.warning("%s: could not apply saved settings: %s", self.name, err)

    async def async_horn(self, seconds: float) -> None:
        """Blow the horn or whistle for a set time."""
        await self._async_send(CMD_HORN, 1)
        try:
            await asyncio.sleep(seconds)
        finally:
            await self._async_send(CMD_HORN, 0)

    async def async_announce(self, line: int | None = None) -> None:
        """Play an announcement: 0 is random, 1 and up pick a specific saying."""
        if line is None:
            line = self.announcement_line
        await self._async_send(CMD_SPEECH, max(0, min(MAX_ANNOUNCEMENT_LINE, int(line))), 0)
