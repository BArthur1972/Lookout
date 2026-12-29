import json
import logging
from collections.abc import Callable

import httpx2
import pytest

from lookout.adapters.telegram import TELEGRAM_BASE_URL, TelegramNotifier

TOKEN = "123456:SECRET-TOKEN"
CHAT_ID = "987654321"
RETRY_DELAY = 1.0

Handler = Callable[[httpx2.Request], httpx2.Response]


class Recorder:
    """Plays back a list of outcomes and records requests and sleeps."""

    def __init__(self, *outcomes: httpx2.Response | Exception) -> None:
        self._outcomes = list(outcomes)
        self.requests: list[httpx2.Request] = []
        self.sleeps: list[float] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)


def ok() -> httpx2.Response:
    return httpx2.Response(200, json={"ok": True})


def failure(status_code: int = 500) -> httpx2.Response:
    return httpx2.Response(status_code, json={"ok": False})


def rate_limited(retry_after: int | None) -> httpx2.Response:
    parameters = {} if retry_after is None else {"retry_after": retry_after}
    body = {"ok": False, "error_code": 429, "parameters": parameters}
    return httpx2.Response(429, json=body)


def make_notifier(client: httpx2.AsyncClient, recorder: Recorder) -> TelegramNotifier:
    return TelegramNotifier(
        client,
        TOKEN,
        CHAT_ID,
        sleep=recorder.sleep,
        retry_delay=RETRY_DELAY,
    )


def make_client(recorder: Recorder) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        base_url=TELEGRAM_BASE_URL,
        transport=httpx2.MockTransport(recorder.handler),
    )


@pytest.mark.anyio
async def test_send_posts_the_text_to_the_chat() -> None:
    recorder = Recorder(ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    (request,) = recorder.requests
    assert request.method == "POST"
    assert request.url.path == f"/bot{TOKEN}/sendMessage"
    assert json.loads(request.content) == {"chat_id": CHAT_ID, "text": "ANT is 131.20"}


@pytest.mark.anyio
async def test_send_does_not_wait_after_a_success() -> None:
    recorder = Recorder(ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert recorder.sleeps == []


@pytest.mark.anyio
async def test_send_retries_after_a_server_error() -> None:
    recorder = Recorder(failure(500), ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert len(recorder.requests) == 2
    assert recorder.sleeps == [RETRY_DELAY]


@pytest.mark.anyio
async def test_send_retries_after_a_network_error() -> None:
    recorder = Recorder(httpx2.ConnectError("no route"), ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert len(recorder.requests) == 2
    assert recorder.sleeps == [RETRY_DELAY]


@pytest.mark.anyio
async def test_send_waits_the_retry_after_time_on_rate_limit() -> None:
    recorder = Recorder(rate_limited(7), ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert len(recorder.requests) == 2
    assert recorder.sleeps == [7]


@pytest.mark.anyio
async def test_send_uses_the_retry_delay_when_rate_limit_has_no_retry_after() -> None:
    recorder = Recorder(rate_limited(None), ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert recorder.sleeps == [RETRY_DELAY]


@pytest.mark.anyio
async def test_send_gives_up_after_three_attempts_without_raising() -> None:
    recorder = Recorder(failure(500), failure(502), failure(503))

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert len(recorder.requests) == 3
    assert recorder.sleeps == [RETRY_DELAY, RETRY_DELAY]


@pytest.mark.anyio
async def test_send_stops_after_a_success_on_the_last_attempt() -> None:
    recorder = Recorder(failure(500), failure(500), ok())

    async with make_client(recorder) as client:
        await make_notifier(client, recorder).send("ANT is 131.20")

    assert len(recorder.requests) == 3


@pytest.mark.anyio
async def test_send_logs_the_status_code_when_it_gives_up(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recorder = Recorder(failure(500), failure(500), failure(503))

    async with make_client(recorder) as client:
        with caplog.at_level(logging.WARNING):
            await make_notifier(client, recorder).send("ANT is 131.20")

    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    assert "503" in errors[0].getMessage()


@pytest.mark.anyio
async def test_send_never_logs_the_token_in_its_own_records(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recorder = Recorder(
        httpx2.ConnectError(f"cannot reach /bot{TOKEN}/sendMessage"),
        failure(500),
        httpx2.ReadTimeout(f"timeout on /bot{TOKEN}/sendMessage"),
    )

    async with make_client(recorder) as client:
        with caplog.at_level(logging.DEBUG):
            await make_notifier(client, recorder).send("ANT is 131.20")

    own_records = [r for r in caplog.records if r.name.startswith("lookout")]
    assert own_records
    assert all("SECRET" not in r.getMessage() for r in own_records)
    assert all(r.exc_info is None for r in own_records)
