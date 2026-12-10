"""Boiler request pacing and priority through the public HTTP client methods."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError

from custom_components.stout_plus import api
from custom_components.stout_plus.api import StoutPlusApi, StoutPlusApiError


class RecordingSession:
    """In-memory transport recording when each HTTP operation starts and finishes."""

    def __init__(self) -> None:
        self.started: list[tuple[str, float]] = []
        self.finished: list[tuple[str, float]] = []
        self.first_started = asyncio.Event()
        self.release_first = asyncio.Event()
        self.fail_first = False
        self.active = 0

    @asynccontextmanager
    async def request(self, url, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]
        loop = asyncio.get_running_loop()
        self.started.append((endpoint, loop.time()))
        assert self.active == 0, "HTTP requests overlapped"
        self.active += 1
        try:
            if len(self.started) == 1:
                self.first_started.set()
                await self.release_first.wait()
                if self.fail_first:
                    raise ClientConnectionError("test disconnect")
            yield MagicMock(json=AsyncMock(return_value={}))
        finally:
            self.active -= 1
            self.finished.append((endpoint, loop.time()))

    get = post = request


async def test_heating_priority_and_fifo(monkeypatch) -> None:
    """Heating commands beat background work without preempting an active read."""
    session = RecordingSession()
    client = StoutPlusApi(session, "boiler.example")
    monkeypatch.setattr(api, "REQUEST_GAP_SECONDS", 0)

    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        tasks.create_task(client.async_get("other_params"))
        await session.first_started.wait()
        # Submit lower-priority work first and FIFO peers in a known order.
        queued = [
            tasks.create_task(client.async_get("additional_params")),
            tasks.create_task(client.async_get("main_params")),
            tasks.create_task(client.async_post_form("apply_power_day", {})),
            tasks.create_task(client.async_post_text("switch_mode", "[0]")),
            tasks.create_task(client.async_post_text("change_crrtrg", "[30]")),
            tasks.create_task(client.async_post_text("change_rmtrg", "[22]")),
        ]
        await asyncio.sleep(0)
        assert not any(task.done() for task in queued)
        session.release_first.set()

    assert [endpoint for endpoint, _ in session.started] == [
        "other_params",
        "switch_mode",
        "change_crrtrg",
        "change_rmtrg",
        "apply_power_day",
        "main_params",
        "additional_params",
    ]


async def test_failed_request_still_leaves_a_quiet_period(monkeypatch) -> None:
    """Leave a gap after a failed HTTP operation before admitting another."""
    session = RecordingSession()
    client = StoutPlusApi(session, "boiler.example")
    session.fail_first = True
    session.release_first.set()
    gap = 0.025
    monkeypatch.setattr(api, "REQUEST_GAP_SECONDS", gap)

    with pytest.raises(StoutPlusApiError, match="GET main_params failed"):
        await client.async_get("main_params")
    await client.async_get("other_params")
    await client.async_post_text("change_crrtrg", "[30]")

    assert len(session.started) == len(session.finished) == 3
    for (_, started), (_, finished) in zip(
        session.started[1:], session.finished[:-1], strict=True
    ):
        assert started - finished >= gap


async def test_cancellation_releases_waiting_and_active_slots(monkeypatch) -> None:
    """A cancelled command must never reach the boiler or block the next poll."""
    session = RecordingSession()
    client = StoutPlusApi(session, "boiler.example")
    monkeypatch.setattr(api, "REQUEST_GAP_SECONDS", 0)
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        active = tasks.create_task(client.async_get("other_params"))
        await session.first_started.wait()
        cancelled = tasks.create_task(client.async_post_text("switch_mode", "[4]"))
        next_poll = tasks.create_task(client.async_get("additional_params"))
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        active.cancel()
        assert await next_poll == {}

    assert [endpoint for endpoint, _ in session.started] == [
        "other_params",
        "additional_params",
    ]
