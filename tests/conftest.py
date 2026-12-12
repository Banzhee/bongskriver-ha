"""Felles oppsett: en falsk Bongskriver-server (aioclient_mock) og en konfigurasjonsoppføring."""

from __future__ import annotations

import copy

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.bongskriver.const import DOMAIN

URL = "https://bongskriver.test"
TOKEN = "hemmelig-nokkel"

HEALTH = {"ok": True, "version": "0.1.0"}
STATUS = {
    "now": "2026-12-12T15:30:00+01:00",
    "next_run": "2026-12-13T06:30:00+01:00",
    "last_result": {"time": "2026-12-12T06:30:04+01:00", "ok": True, "message": "Sendt til skriveren.", "source": "plan"},
    "transport": "network",
    "schedule_enabled": True,
    "cloudprnt": {"last_poll": None, "pending": False, "last_result": None},
    "has_last_png": True,
}
SCHEDULE = {"enabled": True, "time": "06:30", "days": [0, 1, 2, 3, 4, 5, 6], "next_run": "2026-12-13T06:30:00+01:00"}
SHOPPING = {
    "items": [
        {"id": "a1", "text": "Melk", "added": "2026-12-12T10:00:00+01:00", "by": "Kari"},
        {"id": "b2", "text": "Brød", "added": "2026-12-12T10:01:00+01:00", "by": ""},
    ]
}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def mock_server(aioclient_mock: AiohttpClientMocker, **overrides) -> None:
    """Registrer svar for alle lesende endepunkter. overrides: status=…, schedule=…, shopping=…"""
    aioclient_mock.get(f"{URL}/healthz", json=HEALTH)
    aioclient_mock.get(f"{URL}/api/status", json=overrides.get("status", copy.deepcopy(STATUS)))
    aioclient_mock.get(f"{URL}/api/schedule", json=overrides.get("schedule", copy.deepcopy(SCHEDULE)))
    aioclient_mock.get(f"{URL}/api/shopping", json=overrides.get("shopping", copy.deepcopy(SHOPPING)))
    aioclient_mock.get(f"{URL}/api/last.png", content=PNG, headers={"Content-Type": "image/png"})


def mock_down(aioclient_mock: AiohttpClientMocker, exc: BaseException) -> None:
    """Alle endepunkter feiler med `exc` (serveren er nede)."""
    aioclient_mock.clear_requests()
    for path in ("/healthz", "/api/status", "/api/schedule", "/api/shopping", "/api/last.png"):
        aioclient_mock.get(f"{URL}{path}", exc=exc)
    for path in ("/api/schedule", "/api/print", "/api/note", "/api/shopping", "/api/shopping/print"):
        aioclient_mock.post(f"{URL}{path}", exc=exc)


@pytest.fixture
def entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bongskriver",
        data={"url": URL, "api_token": TOKEN, "verify_ssl": False},
    )
    entry.add_to_hass(hass)
    return entry
