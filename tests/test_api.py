"""Klienten mot ekte sokler: nede, henger, bryter tilkoblingen, svarer tull."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
import time

import aiohttp
import pytest

from custom_components.bongskriver.api import (
    BongskriverAuthError,
    BongskriverClient,
    BongskriverConnectionError,
    BongskriverResponseError,
    normalize_url,
)


@pytest.fixture
async def session(socket_enabled) -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as s:
        yield s


async def _server(handler: Callable) -> tuple[asyncio.Server, str]:
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"


async def _stop(server: asyncio.Server) -> None:
    server.close()
    await server.wait_closed()


def _reply(status: str, body: bytes, ctype: str = "application/json") -> Callable:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        await writer.drain()
        writer.close()

    return handler


def test_normalize_url() -> None:
    assert normalize_url("bongskriver.halvarp.no/") == "https://bongskriver.halvarp.no"
    assert normalize_url(" http://10.2.1.124:8080 ") == "http://10.2.1.124:8080"
    assert normalize_url("https://host/sti/?x=1#y") == "https://host/sti"
    for bad in ("", "ftp://host", "https://"):
        with pytest.raises(ValueError):
            normalize_url(bad)


async def test_connection_refused(session: aiohttp.ClientSession) -> None:
    server, url = await _server(_reply("200 OK", b"{}"))
    await _stop(server)  # porten er nå lukket
    client = BongskriverClient(session, url)
    with pytest.raises(BongskriverConnectionError):
        await client.fetch_all()


async def test_hanging_server_times_out(session: aiohttp.ClientSession) -> None:
    """Godtar tilkoblingen og svarer aldri (som et nett der pakkene forsvinner)."""
    release = asyncio.Event()

    async def hang(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    server, url = await _server(hang)
    client = BongskriverClient(session, url, request_timeout=0.5)
    start = time.monotonic()
    with pytest.raises(BongskriverConnectionError, match="innen 0.5 sekunder"):
        await client.fetch_all()
    assert time.monotonic() - start < 2
    release.set()
    await _stop(server)
    await asyncio.sleep(0.05)


async def test_connection_dropped_mid_response(session: aiohttp.ClientSession) -> None:
    async def drop(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{\"ok\": tr")
        await writer.drain()
        writer.transport.abort()

    server, url = await _server(drop)
    with pytest.raises(BongskriverConnectionError):
        await BongskriverClient(session, url).status()
    await _stop(server)


async def test_not_json(session: aiohttp.ClientSession) -> None:
    server, url = await _server(_reply("200 OK", b"<html>Home Assistant</html>", "text/html"))
    with pytest.raises(BongskriverResponseError, match="ikke JSON"):
        await BongskriverClient(session, url).health()
    await _stop(server)


async def test_wrong_service(session: aiohttp.ClientSession) -> None:
    server, url = await _server(_reply("200 OK", b'{"message": "API running."}'))
    with pytest.raises(BongskriverResponseError, match="ikke ut til å være Bongskriver"):
        await BongskriverClient(session, url).health()
    await _stop(server)


async def test_unauthorized(session: aiohttp.ClientSession) -> None:
    server, url = await _server(_reply("401 Unauthorized", '{"ok": false, "message": "Feil API-nøkkel."}'.encode()))
    with pytest.raises(BongskriverAuthError):
        await BongskriverClient(session, url, "feil").status()
    await _stop(server)


async def test_server_error_message(session: aiohttp.ClientSession) -> None:
    body = '{"ok": false, "message": "Skriveren svarer ikke på 10.2.0.129:9100."}'.encode()
    server, url = await _server(_reply("502 Bad Gateway", body))
    with pytest.raises(BongskriverResponseError, match="Skriveren svarer ikke"):
        await BongskriverClient(session, url).print_receipt()
    await _stop(server)


async def test_last_receipt_missing(session: aiohttp.ClientSession) -> None:
    server, url = await _server(_reply("404 Not Found", b'{"detail": "Ingen bong"}'))
    assert await BongskriverClient(session, url).last_receipt() is None
    await _stop(server)
