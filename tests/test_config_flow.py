"""Oppsett, ny nøkkel og endring av tilkoblingen."""

from __future__ import annotations

import aiohttp
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bongskriver.const import DOMAIN

from .conftest import TOKEN, URL, mock_server


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def test_user_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    mock_server(aioclient_mock)
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "bongskriver.test/", "api_token": f" {TOKEN} ", "verify_ssl": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": URL, "api_token": TOKEN, "verify_ssl": False}
    # Nøkkelen sendes som Bearer.
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        (lambda m: m.get(f"{URL}/healthz", exc=aiohttp.ClientConnectionError()), "cannot_connect"),
        (lambda m: m.get(f"{URL}/healthz", exc=TimeoutError()), "cannot_connect"),
        (lambda m: m.get(f"{URL}/healthz", text="<html></html>"), "not_bongskriver"),
        (
            lambda m: (m.get(f"{URL}/healthz", json={"ok": True, "version": "0.1.0"}), m.get(f"{URL}/api/status", status=401)),
            "invalid_auth",
        ),
    ],
)
async def test_user_flow_errors(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, setup, error) -> None:
    setup(aioclient_mock)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": URL, "verify_ssl": False})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    # Retter seg når serveren svarer.
    aioclient_mock.clear_requests()
    mock_server(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": URL, "verify_ssl": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_invalid_url(hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": "ftp://x", "verify_ssl": False})
    assert result["errors"] == {"url": "invalid_url"}


async def test_already_configured(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"url": URL + "/", "verify_ssl": False})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker) -> None:
    mock_server(aioclient_mock)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_token": "ny-nokkel"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["api_token"] == "ny-nokkel"


async def test_reconfigure(hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get("http://10.2.1.124:8080/healthz", json={"ok": True, "version": "0.1.0"})
    aioclient_mock.get("http://10.2.1.124:8080/api/status", json={})
    mock_server(aioclient_mock)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"url": "http://10.2.1.124:8080", "api_token": TOKEN, "verify_ssl": False}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["url"] == "http://10.2.1.124:8080"
