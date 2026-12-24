"""Setup, auto-connect, controls and release."""

from unittest.mock import patch

from bleak.exc import BleakError
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)

from homeassistant.components.bluetooth import async_get_advertisement_callback
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State

from custom_components.lionchief.const import DOMAIN
from custom_components.lionchief.train import volume_level

from .conftest import ADDRESS, NAME, make_service_info

SPEED = "number.lc_0_1_6491_e305_speed"
DIRECTION = "select.lc_0_1_6491_e305_direction"
BELL = "switch.lc_0_1_6491_e305_bell"
LIGHTS = "switch.lc_0_1_6491_e305_headlight"
KEEP = "switch.lc_0_1_6491_e305_keep_connected"
HORN = "button.lc_0_1_6491_e305_horn"
ANNOUNCE = "button.lc_0_1_6491_e305_announcement"
STOP = "button.lc_0_1_6491_e305_stop"


def _writes(client) -> list[str]:
    return [c.args[1].hex() for c in client.write_gatt_char.call_args_list]


async def _setup(hass, options=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=NAME,
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_setup_without_engine(hass: HomeAssistant, enable_bluetooth, mock_establish) -> None:
    """Setup succeeds with the engine off; controls are unavailable."""
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(SPEED).state == STATE_UNAVAILABLE
    assert hass.states.get(KEEP).state == "on"
    mock_establish.assert_not_called()


async def test_auto_connect_and_controls(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Engine advertising triggers a connect; controls send packets."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()

    mock_establish.assert_called_once()
    assert hass.states.get(SPEED).state == "0"
    assert hass.states.get(DIRECTION).state == "forward"

    await hass.services.async_call(
        "number", "set_value", {"entity_id": SPEED, "value": 20}, blocking=True
    )
    await hass.services.async_call(
        "select", "select_option", {"entity_id": DIRECTION, "option": "reverse"}, blocking=True
    )
    await hass.services.async_call("switch", "turn_on", {"entity_id": BELL}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {"entity_id": LIGHTS}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": ANNOUNCE}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": STOP}, blocking=True)
    with patch("custom_components.lionchief.train.asyncio.sleep"):
        await hass.services.async_call("button", "press", {"entity_id": HORN}, blocking=True)

    assert _writes(mock_client) == [
        "004514a7",  # speed 20
        "004602b8",  # reverse
        "004701b8",  # bell on
        "005100af",  # headlight off
        "004d0000b3",  # announcement
        "004500bb",  # stop
        "004801b7",  # horn on
        "004800b8",  # horn off
    ]
    assert hass.states.get(SPEED).state == "0"
    assert hass.states.get(DIRECTION).state == "reverse"
    assert hass.states.get(BELL).state == "on"
    assert hass.states.get(LIGHTS).state == "off"


async def test_release_and_reclaim(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Turning Keep connected off releases the engine and stops auto-connect."""
    entry = await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()

    await hass.services.async_call("switch", "turn_off", {"entity_id": KEEP}, blocking=True)
    assert _writes(mock_client)[-1] == "004b0000b5"
    mock_client.disconnect.assert_awaited()
    assert entry.options["keep_connected"] is False
    assert hass.states.get(SPEED).state == STATE_UNAVAILABLE

    # Engine keeps advertising; HA leaves it for the phone.
    mock_establish.reset_mock()
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    mock_establish.assert_not_called()

    await hass.services.async_call("switch", "turn_on", {"entity_id": KEEP}, blocking=True)
    mock_establish.assert_called_once()
    assert entry.options["keep_connected"] is True


async def test_saved_release_survives_restart(
    hass: HomeAssistant, enable_bluetooth, mock_establish
) -> None:
    """A released engine stays released after a reload."""
    await _setup(hass, options={"keep_connected": False})
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    mock_establish.assert_not_called()
    assert hass.states.get(KEEP).state == "off"


async def test_unload_disconnects(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Unloading hands the engine back."""
    entry = await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    mock_client.disconnect.assert_awaited()


async def test_finds_other_command_characteristic(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """An engine with a different command UUID still works."""
    from unittest.mock import MagicMock

    other = MagicMock(uuid="11111111-2222-3333-4444-555555555555", properties=["read", "write-without-response"])
    notify = MagicMock(uuid="aaaaaaaa-2222-3333-4444-555555555555", properties=["notify"])
    mock_client.services.get_characteristic.return_value = None
    mock_client.services.get_service.return_value.characteristics = [notify, other]
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    await hass.services.async_call("button", "press", {"entity_id": ANNOUNCE}, blocking=True)
    assert mock_client.write_gatt_char.call_args.args[0] is other


async def test_no_command_characteristic_clears_cache(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """No usable characteristic: clear the cache and disconnect."""
    mock_client.services.get_characteristic.return_value = None
    mock_client.services.get_service.return_value = None
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    mock_client.clear_cache.assert_awaited()
    mock_client.disconnect.assert_awaited()
    assert hass.states.get(SPEED).state == STATE_UNAVAILABLE


async def test_subscribes_to_status(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """The status characteristic is subscribed on connect."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    mock_client.start_notify.assert_awaited_once()
    assert "notify" in mock_client.start_notify.call_args.args[0].properties


async def test_reconnects_after_drop(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """An unexpected drop is retried without a new advertisement."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert mock_establish.call_count == 1
    on_drop = mock_establish.call_args.kwargs["disconnected_callback"]

    with (
        patch("custom_components.lionchief.train.RECONNECT_INTERVAL_SECONDS", 0),
        patch(
            "custom_components.lionchief.train.bluetooth.async_ble_device_from_address",
            return_value=make_service_info().device,
        ),
    ):
        on_drop(mock_client)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(SPEED).state == "0"  # back to available
    assert mock_establish.call_count == 2


async def test_no_reconnect_after_release(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """A drop caused by Release does not reconnect."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    on_drop = mock_establish.call_args.kwargs["disconnected_callback"]
    await hass.services.async_call("switch", "turn_off", {"entity_id": KEEP}, blocking=True)
    with patch("custom_components.lionchief.train.RECONNECT_INTERVAL_SECONDS", 0):
        on_drop(mock_client)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_establish.call_count == 1


async def test_announcement_line(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """The chosen announcement number is sent; 0 stays random."""
    await _setup(hass)
    line = "number.lc_0_1_6491_e305_announcement_number"
    assert hass.states.get(line).state == "0"
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    await hass.services.async_call("number", "set_value", {"entity_id": line, "value": 3}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": ANNOUNCE}, blocking=True)
    assert _writes(mock_client)[-1] == "004d0300b0"


async def test_momentum_eases_speed(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """With momentum on, speed steps one at a time; Stop is immediate."""
    momentum = "select.lc_0_1_6491_e305_momentum"
    await _setup(hass)
    assert hass.states.get(momentum).state == "off"
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    await hass.services.async_call("select", "select_option", {"entity_id": momentum, "option": "medium"}, blocking=True)

    with patch("custom_components.lionchief.train.asyncio.sleep"):
        await hass.services.async_call("number", "set_value", {"entity_id": SPEED, "value": 4}, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert _writes(mock_client) == ["004501ba", "004502b9", "004503b8", "004504b7"]
    assert hass.states.get(SPEED).state == "4"

    mock_client.write_gatt_char.reset_mock()
    await hass.services.async_call("button", "press", {"entity_id": STOP}, blocking=True)
    assert _writes(mock_client) == ["004500bb"]


async def test_momentum_off_is_immediate(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Default: one packet straight to the new speed."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    await hass.services.async_call("number", "set_value", {"entity_id": SPEED, "value": 16}, blocking=True)
    assert _writes(mock_client) == ["004510ab"]


VOLUME = "number.lc_0_1_6491_e305_volume"


async def _set_volume(hass: HomeAssistant, value: int) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": VOLUME, "value": value}, blocking=True
    )


async def test_volume_unset_leaves_engine_alone(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Until a volume is chosen, connecting sends nothing."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert hass.states.get(VOLUME).state == "unknown"
    assert _writes(mock_client) == []


async def test_volume_set_while_off_is_sent_on_connect(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Setting volume does not wake the engine; the next connect applies it."""
    await _setup(hass)
    await _set_volume(hass, 35)
    assert hass.states.get(VOLUME).state == "35"
    mock_establish.assert_not_called()

    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert _writes(mock_client) == ["004c02b2"]


async def test_volume_set_while_connected(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """A live change is sent at once."""
    await _setup(hass)
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    await _set_volume(hass, 100)
    await _set_volume(hass, 0)
    assert _writes(mock_client) == ["004c07ad", "004c00b4"]


async def test_volume_failure_does_not_block_connect(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """If the engine refuses the volume command, the controls still work."""
    await _setup(hass)
    await _set_volume(hass, 35)
    mock_client.write_gatt_char.side_effect = BleakError("nope")
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert hass.states.get(SPEED).state == "0"


async def test_volume_restored(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """The volume survives a Home Assistant restart."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(VOLUME, "35"),
                {
                    "native_max_value": 100,
                    "native_min_value": 0,
                    "native_step": 1,
                    "native_unit_of_measurement": "%",
                    "native_value": 35,
                },
            )
        ],
    )
    await _setup(hass)
    assert hass.states.get(VOLUME).state == "35"
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()
    assert _writes(mock_client) == ["004c02b2"]


@pytest.mark.parametrize(
    ("percent", "level"), [(0, 0), (1, 1), (35, 2), (50, 4), (100, 7)]
)
def test_volume_level(percent: int, level: int) -> None:
    """Percent maps to the engine's 0-7 steps."""
    assert volume_level(percent) == level


E = "lc_0_1_6491_e305"


async def _connect(hass: HomeAssistant) -> None:
    async_get_advertisement_callback(hass)(make_service_info())
    await hass.async_block_till_done()


async def _number(hass: HomeAssistant, key: str, value: int) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": f"number.{E}_{key}", "value": value}, blocking=True
    )


async def test_sound_volumes_and_pitch(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Each sound has its own id; pitch rides along once chosen."""
    await _setup(hass)
    await _connect(hass)
    assert _writes(mock_client) == []
    await _number(hass, "horn_volume", 35)
    await _number(hass, "bell_volume", 0)
    await _number(hass, "announcement_volume", 100)
    await _number(hass, "engine_volume", 50)
    await _number(hass, "horn_pitch", -2)
    await _number(hass, "bell_pitch", 1)
    assert [w[:-2] for w in _writes(mock_client)] == [
        "00440102", "00440200", "00440307", "00440404", "00440102fe", "0044020001",
    ]
    assert all(sum(bytes.fromhex(w)) % 256 == 0 for w in _writes(mock_client))


async def test_settings_resent_on_connect(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Settings chosen with the engine off all go out on connect, once each."""
    await _setup(hass)
    await _set_volume(hass, 100)
    await _number(hass, "announcement_volume", 35)
    await hass.services.async_call("switch", "turn_off", {"entity_id": f"switch.{E}_smoke"}, blocking=True)
    mock_establish.assert_not_called()
    await _connect(hass)
    assert [w[:-2] for w in _writes(mock_client)] == ["004c07", "00440302", "005000"]


async def test_speed_limit(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """The limit caps new speeds and slows a faster train."""
    await _setup(hass)
    await _connect(hass)
    await _number(hass, "speed", 20)
    await _number(hass, "speed_limit", 10)
    assert hass.states.get(SPEED).state == "10"
    await _number(hass, "speed", 31)
    assert [w[:-2] for w in _writes(mock_client)] == ["004514", "00450a", "00450a"]


async def test_settings_restored(
    hass: HomeAssistant, enable_bluetooth, mock_establish, mock_client
) -> None:
    """Sound volume and smoke-off survive a restart."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (State(f"number.{E}_horn_volume", "35"), {"native_max_value": 100, "native_min_value": 0, "native_step": 1, "native_unit_of_measurement": "%", "native_value": 35}),
            (State(f"switch.{E}_smoke", "off"), {}),
        ],
    )
    await _setup(hass)
    assert hass.states.get(f"number.{E}_horn_volume").state == "35"
    await _connect(hass)
    assert [w[:-2] for w in _writes(mock_client)] == ["00440102", "005000"]
