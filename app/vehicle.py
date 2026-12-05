import asyncio
import json
import math
import random
import time
from datetime import datetime, timedelta

from . import config


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    radius = 6_371_000
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    delta_p = p2 - p1
    delta_l = math.radians(b[1] - a[1])
    h = (
        math.sin(delta_p / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(delta_l / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(h))


def bearing(a: tuple[float, float], b: tuple[float, float]) -> int:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    delta_l = math.radians(b[1] - a[1])
    y = math.sin(delta_l) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(delta_l)
    return int((math.degrees(math.atan2(y, x)) + 360) % 360)


def seconds_until_midnight() -> int:
    now = datetime.now(config.TIMEZONE)
    midnight = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(1, int((midnight - now).total_seconds()))


class SimVehicle:
    def __init__(self, tracker_id: int, route: list, redis, interval: int):
        self.id = tracker_id
        self.route = route
        self.r = redis
        self.interval = interval
        self.idx = random.randrange(len(route))
        self.offset = 0.0
        self.dwell = 0
        self.target_speed = random.uniform(22, 45)

    def _pos_and_heading(self) -> tuple[float, float, int, float]:
        a = self.route[self.idx][:2]
        b = self.route[(self.idx + 1) % len(self.route)][:2]
        segment_length = max(haversine_m(a, b), 1)
        fraction = min(self.offset / segment_length, 1.0)
        lat = a[0] + (b[0] - a[0]) * fraction
        lng = a[1] + (b[1] - a[1]) * fraction
        return lat, lng, bearing(a, b), segment_length

    def tick(self) -> tuple[float, float, float, int]:
        """Advance one interval and return latitude, longitude, speed, and heading."""
        lat, lng, heading, segment_length = self._pos_and_heading()

        if self.dwell > 0:
            self.dwell -= self.interval
            return lat, lng, 0.0, heading

        speed = max(5.0, self.target_speed + random.uniform(-4, 4))
        self.offset += (speed / 3.6) * self.interval

        while self.offset >= segment_length:
            self.offset -= segment_length
            self.idx = (self.idx + 1) % len(self.route)
            stop = self.route[self.idx][2]
            if stop > 0:
                self.dwell = stop
                self.offset = 0
                lat, lng, heading, _ = self._pos_and_heading()
                return lat, lng, 0.0, heading
            _, _, _, segment_length = self._pos_and_heading()

        lat, lng, heading, _ = self._pos_and_heading()
        return lat, lng, round(speed, 1), heading

    async def write(
        self, lat: float, lng: float, speed: float, heading: int
    ) -> None:
        now = int(time.time())
        tracker_id = self.id
        location_key = f"tracker:{tracker_id}:loc"
        stats_key = f"tracker:{tracker_id}:stats"
        trail_key = f"tracker:{tracker_id}:trail"

        pipe = self.r.pipeline()
        pipe.hset(
            location_key,
            mapping={
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "speed": speed,
                "heading": heading,
                "ts": now,
            },
        )
        pipe.expire(location_key, config.LOC_TTL)

        pipe.lpush(
            trail_key,
            json.dumps({"lat": round(lat, 6), "lng": round(lng, 6), "ts": now}),
        )
        pipe.ltrim(trail_key, 0, config.TRAIL_MAX - 1)
        pipe.expire(trail_key, config.TRAIL_TTL)

        pipe.hincrby(stats_key, "runtime", self.interval)
        if speed < config.IDLE_SPEED_KMH:
            pipe.hincrby(stats_key, "idle", self.interval)
        pipe.hset(stats_key, "lastTs", now)
        pipe.expire(stats_key, seconds_until_midnight())
        pipe.sadd("tracker:live", tracker_id)
        await pipe.execute()

    async def step(self) -> None:
        lat, lng, speed, heading = self.tick()
        await self.write(lat, lng, speed, heading)

    async def run(self) -> None:
        await self.step()
        await asyncio.sleep(random.uniform(1, self.interval))
        while True:
            await self.step()
            await asyncio.sleep(self.interval)
