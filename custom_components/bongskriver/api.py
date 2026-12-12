"""Klient for Bongskriver-API-et.

Alt nettverksarbeid skjer her. Hver forespørsel har et fast tidsavbrudd, og alle feil kommer
ut som én av tre typer (se under), slik at resten av integrasjonen aldri får et uventet
unntak fra aiohttp. Modulen importerer ikke Home Assistant og kan testes alene.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Iterable
from dataclasses import dataclass, field
import json
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

# Tidsavbrudd i sekunder. Henting av status skal gå fort, så en server som henger ikke holder
# Home Assistant opptatt. Utskrift kan ta tid: bongen bygges på nytt, og mandager lager
# ChatGPT middagslisten (opptil 150 s på serveren).
CONNECT_TIMEOUT = 10.0  # også for utskrift: er nettet borte, gis det opp etter 10 s
REQUEST_TIMEOUT = 10.0
COMMAND_TIMEOUT = 30.0
PRINT_TIMEOUT = 200.0
MAX_RESPONSE_BYTES = 20 * 1024 * 1024


class BongskriverError(Exception):
    """Felles basisklasse for alle feil fra klienten."""


class BongskriverConnectionError(BongskriverError):
    """Serveren svarer ikke: nede, feil adresse, tidsavbrudd eller TLS-feil."""


class BongskriverAuthError(BongskriverError):
    """Serveren avviste API-nøkkelen (HTTP 401)."""


class BongskriverResponseError(BongskriverError):
    """Serveren svarte, men med en feil eller noe uventet."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def normalize_url(value: str) -> str:
    """«bongskriver.halvarp.no/» → «https://bongskriver.halvarp.no». ValueError hvis ugyldig."""
    text = str(value or "").strip()
    if "://" not in text:
        text = "https://" + text
    url = URL(text)
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("ugyldig adresse")
    return str(url.with_query(None).with_fragment(None)).rstrip("/")


@dataclass(slots=True)
class BongskriverData:
    """Det integrasjonen henter hvert 30. sekund."""

    version: str | None = None
    status: dict[str, Any] = field(default_factory=dict)
    schedule: dict[str, Any] = field(default_factory=dict)
    shopping: list[dict[str, Any]] = field(default_factory=list)


def _describe(err: BaseException) -> str:
    """Feilen som tekst. str() på enkelte aiohttp-feil kan selv kaste, så det fanges her."""
    try:
        text = str(err)
    except Exception:  # noqa: BLE001
        text = ""
    return f"{type(err).__name__}: {text}" if text else type(err).__name__


def _message(data: Any) -> str | None:
    if isinstance(data, dict):
        for key in ("message", "detail"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _items(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Handlelisten, med bare varer som har id og tekst."""
    raw = data.get("items")
    if not isinstance(raw, list):
        return []
    return [
        item
        for item in raw
        if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("text"), str)
    ]


async def _gather_or_cancel(*aws: Awaitable[Any]) -> list[Any]:
    """Som asyncio.gather, men avbryter de andre forespørslene når én feiler."""
    tasks = [asyncio.ensure_future(aw) for aw in aws]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


class BongskriverClient:
    """Asynkron klient. Bruker Home Assistants felles aiohttp-økt og lukker den aldri."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        token: str | None = None,
        *,
        request_timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._token = (token or "").strip() or None
        self.request_timeout = request_timeout

    async def _raw(
        self, method: str, path: str, *, payload: Any = None, timeout: float | None = None
    ) -> tuple[int, bytes]:
        timeout = timeout or self.request_timeout
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            # To lag: aiohttp sitt eget tidsavbrudd, og asyncio.timeout rundt alt, så selv
            # en server som godtar tilkoblingen og aldri svarer, slippes etter `timeout` sekunder.
            async with asyncio.timeout(timeout):
                async with self._session.request(
                    method,
                    self.url + path,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=timeout, sock_connect=min(timeout, CONNECT_TIMEOUT)),
                ) as resp:
                    length = resp.headers.get("Content-Length", "")
                    if length.isdigit() and int(length) > MAX_RESPONSE_BYTES:
                        raise BongskriverResponseError("Svaret fra Bongskriver er for stort.", resp.status)
                    return resp.status, await resp.read()
        except BongskriverError:
            raise
        except TimeoutError as err:
            raise BongskriverConnectionError(f"Bongskriver svarte ikke innen {timeout:g} sekunder.") from err
        except (aiohttp.ClientError, OSError) as err:  # OSError bør fanges av aiohttp, men for sikkerhets skyld
            raise BongskriverConnectionError(f"Fikk ikke kontakt med Bongskriver ({_describe(err)}).") from err

    async def _json(
        self, method: str, path: str, *, payload: Any = None, timeout: float | None = None
    ) -> dict[str, Any]:
        status, body = await self._raw(method, path, payload=payload, timeout=timeout)
        if status == 401:
            raise BongskriverAuthError("Bongskriver krever en gyldig API-nøkkel (HTTP 401).")
        data: Any = None
        if body:
            try:
                data = json.loads(body)
            except ValueError:
                data = None
        if status >= 400:
            raise BongskriverResponseError(_message(data) or f"Bongskriver svarte HTTP {status}.", status)
        if not isinstance(data, dict):
            raise BongskriverResponseError("Uventet svar (ikke JSON). Er adressen riktig?", status)
        if data.get("ok") is False:
            raise BongskriverResponseError(_message(data) or "Bongskriver meldte en feil.", status)
        return data

    # ------------------------------------------------------------------ lesing

    async def health(self) -> dict[str, Any]:
        """/healthz er alltid åpen. Brukes til å sjekke at adressen faktisk er Bongskriver."""
        data = await self._json("GET", "/healthz")
        if data.get("ok") is not True or "version" not in data:
            raise BongskriverResponseError("Adressen svarer, men ser ikke ut til å være Bongskriver.")
        return data

    async def status(self) -> dict[str, Any]:
        return await self._json("GET", "/api/status")

    async def fetch_all(self) -> BongskriverData:
        health, status, schedule, shopping = await _gather_or_cancel(
            self.health(),
            self.status(),
            self._json("GET", "/api/schedule"),
            self._json("GET", "/api/shopping"),
        )
        version = health.get("version")
        return BongskriverData(
            version=str(version) if version is not None else None,
            status=status,
            schedule=schedule,
            shopping=_items(shopping),
        )

    async def last_receipt(self) -> bytes | None:
        """Den sist utskrevne bongen som PNG, eller None hvis ingen er skrevet ut ennå."""
        status, body = await self._raw("GET", "/api/last.png", timeout=COMMAND_TIMEOUT)
        if status == 401:
            raise BongskriverAuthError("Bongskriver krever en gyldig API-nøkkel (HTTP 401).")
        if status == 404:
            return None
        if status >= 400:
            raise BongskriverResponseError(f"Bongskriver svarte HTTP {status}.", status)
        if not body.startswith(b"\x89PNG"):
            raise BongskriverResponseError("Siste bong er ikke et PNG-bilde.", status)
        return body

    # ------------------------------------------------------------------ kommandoer

    async def set_schedule(
        self, *, enabled: bool | None = None, time: str | None = None, days: list[int] | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if enabled is not None:
            payload["enabled"] = bool(enabled)
        if time is not None:
            payload["time"] = time
        if days is not None:
            payload["days"] = sorted(set(days))
        return await self._json("POST", "/api/schedule", payload=payload, timeout=COMMAND_TIMEOUT)

    async def print_receipt(self) -> str:
        data = await self._json("POST", "/api/print", timeout=PRINT_TIMEOUT)
        return _message(data) or "Bongen er sendt til skriveren."

    async def print_shopping_list(self, clear: bool = True) -> tuple[str, list[dict[str, Any]]]:
        data = await self._json("POST", "/api/shopping/print", payload={"clear": clear}, timeout=PRINT_TIMEOUT)
        return _message(data) or "Handlelisten er sendt til skriveren.", _items(data)

    async def add_shopping_items(self, items: Iterable[str], by: str = "Home Assistant") -> list[dict[str, Any]]:
        data = await self._json(
            "POST", "/api/shopping", payload={"items": list(items), "by": by}, timeout=COMMAND_TIMEOUT
        )
        return _items(data)

    async def remove_shopping_item(self, item_id: str) -> list[dict[str, Any]]:
        data = await self._json("DELETE", f"/api/shopping/{quote(item_id, safe='')}", timeout=COMMAND_TIMEOUT)
        return _items(data)

    async def print_note(
        self,
        text: str,
        *,
        title: str | None = None,
        size: str | None = None,
        symbol: str | None = None,
        sender: str | None = None,
    ) -> str:
        payload: dict[str, Any] = {"text": text}
        for key, value in (("title", title), ("size", size), ("symbol", symbol), ("from", sender)):
            if value:
                payload[key] = value
        data = await self._json("POST", "/api/note", payload=payload, timeout=PRINT_TIMEOUT)
        return _message(data) or "Lappen er sendt til skriveren."
