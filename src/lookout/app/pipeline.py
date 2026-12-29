import asyncio
import logging
from contextlib import aclosing

from lookout.app.engine import Engine
from lookout.core.messages import format_alert
from lookout.core.models import Alert, PriceTick
from lookout.ports import Notifier, TradeSource

TICK_QUEUE_SIZE = 10_000

logger = logging.getLogger(__name__)


async def run_pipeline(
    source: TradeSource,
    engine: Engine,
    notifier: Notifier,
    tickers: set[str],
) -> None:
    """
    Run the stream, the engine and the notifier together until one of them ends.

    The tasks share one TaskGroup, so an error in one cancels the others. When
    the source ends, each queue shuts down in turn, and the pipeline returns
    after it delivers every alert that is already queued.
    """
    ticks = asyncio.Queue[PriceTick](maxsize=TICK_QUEUE_SIZE)
    alerts = asyncio.Queue[Alert]()

    async with asyncio.TaskGroup() as group:
        group.create_task(_read_ticks(source, tickers, ticks))
        group.create_task(_run_engine(engine, ticks, alerts))
        group.create_task(_send_alerts(notifier, alerts))


async def _read_ticks(
    source: TradeSource, tickers: set[str], ticks: asyncio.Queue[PriceTick]
) -> None:
    try:
        async with aclosing(source.ticks(tickers)) as stream:
            async for tick in stream:
                await ticks.put(tick)
    finally:
        ticks.shutdown()


async def _run_engine(
    engine: Engine, ticks: asyncio.Queue[PriceTick], alerts: asyncio.Queue[Alert]
) -> None:
    try:
        while True:
            try:
                tick = await ticks.get()
            except asyncio.QueueShutDown:
                return
            await engine.process(tick, alerts.put)
    finally:
        alerts.shutdown()


async def _send_alerts(notifier: Notifier, alerts: asyncio.Queue[Alert]) -> None:
    while True:
        try:
            alert = await alerts.get()
        except asyncio.QueueShutDown:
            return
        text = format_alert(alert)
        logger.info("Sending alert: %s", text)
        await notifier.send(text)
