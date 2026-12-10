"""Local HTTP API client for a Stout Plus boiler."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from enum import IntEnum
from itertools import count
from typing import Any

from aiohttp import ClientError, ClientSession

REQUEST_GAP_SECONDS = 1.0


class _Priority(IntEnum):
    HEATING_COMMAND = 0
    WRITE = 1
    HEATING_READ = 2
    POLL = 3


class StoutPlusApiError(Exception):
    """Base exception for communication with the boiler."""


class StoutPlusApi:
    """Small asynchronous wrapper around the boiler HTTP interface."""

    def __init__(self, session: ClientSession, host: str, timeout: int = 10) -> None:
        """Initialize the API client."""
        self._session = session
        self._host = host.strip().removeprefix("http://").rstrip("/")
        self._timeout = timeout
        self._sequence = count()
        self._waiting: set[tuple[_Priority, int]] = set()
        self._active = False
        self._changed = asyncio.Event()
        self._next_request_at = 0.0

    @property
    def host(self) -> str:
        """Return the normalized boiler host."""
        return self._host

    @asynccontextmanager
    async def _request_slot(self, priority: _Priority) -> AsyncIterator[None]:
        """Pace a single boiler's requests, keeping FIFO order within each priority."""
        loop = asyncio.get_running_loop()
        ticket = (priority, next(self._sequence))
        self._waiting.add(ticket)
        acquired = False
        try:
            while True:
                if self._active or ticket != min(self._waiting):
                    await self._changed.wait()
                    continue
                delay = self._next_request_at - loop.time()
                if delay <= 0:
                    break
                # Recheck priority after the quiet period: a command may arrive.
                await asyncio.sleep(delay)
            self._active = True
            acquired = True
            yield
        finally:
            self._waiting.remove(ticket)
            if acquired:
                self._next_request_at = loop.time() + REQUEST_GAP_SECONDS
                self._active = False
            self._changed.set()
            self._changed = asyncio.Event()

    async def async_get(self, endpoint: str) -> dict[str, Any]:
        """Fetch and decode a JSON endpoint."""
        priority = (
            _Priority.HEATING_READ if endpoint == "main_params" else _Priority.POLL
        )
        try:
            async with self._request_slot(priority), asyncio.timeout(self._timeout):
                async with self._session.get(self._url(endpoint)) as response:
                    response.raise_for_status()
                    data = await response.json(content_type=None)
        except (TimeoutError, ClientError, ValueError) as err:
            raise StoutPlusApiError(f"GET {endpoint} failed: {err}") from err

        if not isinstance(data, dict):
            raise StoutPlusApiError(f"GET {endpoint} returned invalid data")
        return data

    async def async_post_text(self, endpoint: str, value: str) -> None:
        """Post the text payload format used by boiler controls."""
        await self._async_post(
            endpoint,
            data=value,
            headers={"Content-Type": "text/plain;charset=UTF-8"},
        )

    async def async_post_form(self, endpoint: str, data: dict[str, str]) -> None:
        """Post a form payload used by schedule and power controls."""
        await self._async_post(endpoint, data=data)

    async def _async_post(
        self,
        endpoint: str,
        *,
        data: str | dict[str, str],
        headers: dict[str, str] | None = None,
    ) -> None:
        priority = (
            _Priority.HEATING_COMMAND
            if endpoint in {"change_crrtrg", "change_rmtrg", "switch_mode"}
            else _Priority.WRITE
        )
        try:
            async with self._request_slot(priority), asyncio.timeout(self._timeout):
                async with self._session.post(
                    self._url(endpoint), data=data, headers=headers
                ) as response:
                    response.raise_for_status()
        except (TimeoutError, ClientError) as err:
            raise StoutPlusApiError(f"POST {endpoint} failed: {err}") from err

    def _url(self, endpoint: str) -> str:
        return f"http://{self._host}/{endpoint.lstrip('/')}"
