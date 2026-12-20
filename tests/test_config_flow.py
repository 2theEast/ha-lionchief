"""Config flow tests."""

from unittest.mock import patch

import pytest

from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.lionchief.const import DOMAIN

from .conftest import ADDRESS, NAME, make_service_info


@pytest.fixture(autouse=True)
def no_setup():
    """Do not run entry setup during flow tests."""
    with patch("custom_components.lionchief.async_setup_entry", return_value=True):
        yield


async def test_bluetooth_discovery(hass: HomeAssistant, enable_bluetooth) -> None:
    """A discovered engine is offered and added."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=make_service_info()
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "bluetooth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    assert result["result"].unique_id == ADDRESS


async def test_bluetooth_not_lionchief(hass: HomeAssistant, enable_bluetooth) -> None:
    """Something without the LionChief service is turned away."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_BLUETOOTH},
        data=make_service_info(name="Fridge", uuids=[]),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


async def test_user_step_picks_engine(hass: HomeAssistant, enable_bluetooth) -> None:
    """Manual add lists advertising engines."""
    with patch(
        "custom_components.lionchief.config_flow.async_discovered_service_info",
        return_value=[make_service_info(), make_service_info("AA:BB:CC:DD:EE:FF", "Fridge", [])],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME


async def test_user_step_none_found(hass: HomeAssistant, enable_bluetooth) -> None:
    """No engines advertising gives a clear abort."""
    with patch(
        "custom_components.lionchief.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"
