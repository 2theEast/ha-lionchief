"""Fixtures for LionChief tests."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
import pytest

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak

ADDRESS = "E3:05:CF:98:24:42"
NAME = "LC-0-1-6491-E305"
SERVICE_UUID = "e20a39f4-73f5-4bc4-a12f-17d1ad07a961"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components in every test."""
    yield


def make_service_info(
    address: str = ADDRESS, name: str = NAME, uuids: list[str] | None = None
) -> BluetoothServiceInfoBleak:
    """Build an advertisement like the engine's."""
    uuids = [SERVICE_UUID] if uuids is None else uuids
    device = BLEDevice(address, name, {})
    adv = AdvertisementData(
        local_name=name,
        manufacturer_data={},
        service_data={},
        service_uuids=uuids,
        tx_power=None,
        rssi=-75,
        platform_data=(),
    )
    return BluetoothServiceInfoBleak(
        name=name,
        address=address,
        rssi=-75,
        manufacturer_data={},
        service_data={},
        service_uuids=uuids,
        source="local",
        device=device,
        advertisement=adv,
        connectable=True,
        time=time.monotonic(),
        tx_power=None,
    )


@pytest.fixture
def mock_client():
    """A connected Bleak client that records writes."""
    client = MagicMock()
    client.is_connected = True
    client.write_gatt_char = AsyncMock()
    client.disconnect = AsyncMock()
    client.clear_cache = AsyncMock()
    client.start_notify = AsyncMock()
    status = MagicMock(uuid="08590f7e-db05-467e-8757-72f6faeb14d3", properties=["read", "notify"])
    char = MagicMock(uuid="08590f7e-db05-467e-8757-72f6faeb13d4", properties=["write"])
    service = MagicMock(uuid=SERVICE_UUID, characteristics=[status, char])
    client.services = MagicMock()
    client.services.__iter__.return_value = [service]
    client.services.get_characteristic.return_value = char
    client.services.get_service.return_value = service
    return client


@pytest.fixture
def mock_establish(mock_client):
    """Patch establish_connection to hand back mock_client."""
    with patch(
        "custom_components.lionchief.train.establish_connection",
        AsyncMock(return_value=mock_client),
    ) as est:
        yield est
