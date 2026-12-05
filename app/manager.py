import asyncio
import logging
import time

from . import config
from .routes import ROUTES
from .vehicle import SimVehicle

logger = logging.getLogger(__name__)


class SimulationManager:
    def __init__(self, redis):
        self.r = redis
        self.tasks: dict[int, asyncio.Task] = {}
        self.vehicles: dict[int, SimVehicle] = {}
        self.last_keepalive = time.time()
        self.interval = 60
        self._lock = asyncio.Lock()

    async def start(self, tracker_ids: list[int], interval: int) -> None:
        async with self._lock:
            self.interval = interval
            self.last_keepalive = time.time()
            wanted = set(tracker_ids)

            for tracker_id in list(self.tasks):
                if tracker_id not in wanted:
                    await self._remove(tracker_id)

            for index, tracker_id in enumerate(sorted(wanted)):
                task = self.tasks.get(tracker_id)
                if task is not None and not task.done():
                    self.vehicles[tracker_id].interval = interval
                    continue

                vehicle = SimVehicle(
                    tracker_id, ROUTES[index % len(ROUTES)], self.r, interval
                )
                task = asyncio.create_task(vehicle.run())
                task.add_done_callback(
                    lambda completed, tid=tracker_id: self._log_task_failure(
                        tid, completed
                    )
                )
                self.vehicles[tracker_id] = vehicle
                self.tasks[tracker_id] = task

    def _log_task_failure(self, tracker_id: int, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "Simulation task for tracker %s failed",
                tracker_id,
                exc_info=(type(error), error, error.__traceback__),
            )

    async def _remove(self, tracker_id: int) -> None:
        task = self.tasks.pop(tracker_id, None)
        self.vehicles.pop(tracker_id, None)
        if task is not None:
            if not task.done():
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Simulation task for tracker %s failed", tracker_id)
        await self.r.srem("tracker:live", tracker_id)
        await self.r.delete(f"tracker:{tracker_id}:loc")

    async def stop(self) -> None:
        async with self._lock:
            for tracker_id in list(self.tasks):
                await self._remove(tracker_id)

    def keepalive(self) -> None:
        self.last_keepalive = time.time()

    def status(self) -> dict:
        active_ids = sorted(
            tracker_id
            for tracker_id, task in self.tasks.items()
            if not task.done()
        )
        return {
            "running": bool(active_ids),
            "trackerIds": active_ids,
            "intervalSeconds": self.interval,
            "secondsSinceKeepalive": int(time.time() - self.last_keepalive),
        }

    async def watchdog(self) -> None:
        """Stop the simulation if Java stops sending keepalives."""
        while True:
            await asyncio.sleep(10)
            if self.status()["running"] and (
                time.time() - self.last_keepalive > config.AUTO_STOP_SECONDS
            ):
                await self.stop()
