import asyncio
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SIM_API_KEY", "test-key")

from fastapi import HTTPException

from app.manager import SimulationManager
from app.main import StartRequest, require_key
from app.vehicle import SimVehicle, bearing, haversine_m


class FakePipeline:
    def __init__(self):
        self.commands = []

    def hset(self, *args, **kwargs):
        self.commands.append(("hset", args, kwargs))
        return self

    def expire(self, *args):
        self.commands.append(("expire", args, {}))
        return self

    def lpush(self, *args):
        self.commands.append(("lpush", args, {}))
        return self

    def ltrim(self, *args):
        self.commands.append(("ltrim", args, {}))
        return self

    def hincrby(self, *args):
        self.commands.append(("hincrby", args, {}))
        return self

    def sadd(self, *args):
        self.commands.append(("sadd", args, {}))
        return self

    async def execute(self):
        return []


class FakeRedis:
    def __init__(self):
        self.pipe = FakePipeline()
        self.removed = []
        self.deleted = []

    def pipeline(self):
        return self.pipe

    async def srem(self, *args):
        self.removed.append(args)

    async def delete(self, *args):
        self.deleted.append(args)


class VehicleTests(unittest.IsolatedAsyncioTestCase):
    def test_distance_and_bearing(self):
        self.assertAlmostEqual(haversine_m((0, 0), (0, 1)), 111_195, delta=10)
        self.assertEqual(bearing((0, 0), (0, 1)), 90)

    def test_tick_moves_between_waypoints(self):
        vehicle = SimVehicle(
            1,
            [(0.0, 0.0, 0), (0.0, 1.0, 0)],
            FakeRedis(),
            interval=1,
        )
        vehicle.idx = 0
        vehicle.target_speed = 36

        with patch("app.vehicle.random.uniform", return_value=0):
            lat, lng, speed, heading = vehicle.tick()

        self.assertEqual(lat, 0)
        self.assertGreater(lng, 0)
        self.assertLess(lng, 1)
        self.assertEqual(speed, 36)
        self.assertEqual(heading, 90)

    def test_tick_waits_at_a_stop(self):
        vehicle = SimVehicle(
            1,
            [(0.0, 0.0, 5), (0.0, 1.0, 0)],
            FakeRedis(),
            interval=3,
        )
        vehicle.idx = 0
        vehicle.dwell = 5

        self.assertEqual(vehicle.tick()[:3], (0.0, 0.0, 0.0))
        self.assertEqual(vehicle.dwell, 2)
        self.assertEqual(vehicle.tick()[:3], (0.0, 0.0, 0.0))
        self.assertEqual(vehicle.dwell, -1)

    async def test_write_publishes_required_redis_keys_and_idle_stats(self):
        redis = FakeRedis()
        vehicle = SimVehicle(7, [(0, 0, 0), (0, 1, 0)], redis, interval=60)

        await vehicle.write(23.7, 90.4, 0, 180)

        command_names = [command[0] for command in redis.pipe.commands]
        self.assertIn(
            "tracker:7:loc",
            [
                command[1][0]
                for command in redis.pipe.commands
                if command[0] == "expire"
            ],
        )
        self.assertIn(
            "tracker:7:trail",
            [
                command[1][0]
                for command in redis.pipe.commands
                if command[0] == "lpush"
            ],
        )
        self.assertIn(
            (("tracker:7:stats", "idle", 60), {}),
            [
                (command[1], command[2])
                for command in redis.pipe.commands
                if command[0] == "hincrby"
            ],
        )
        self.assertEqual(command_names[-1], "sadd")
        self.assertEqual(redis.pipe.commands[-1][1], ("tracker:live", 7))


class ApiValidationTests(unittest.TestCase):
    def test_tracker_ids_must_be_positive(self):
        with self.assertRaises(ValueError):
            StartRequest(trackerIds=[0])

    def test_api_key_validation_handles_non_ascii_input(self):
        require_key("test-key")
        with self.assertRaises(HTTPException) as error:
            require_key("不正确")
        self.assertEqual(error.exception.status_code, 401)


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_reconciles_tracker_set_without_duplicate_tasks(self):
        redis = FakeRedis()

        class WaitingVehicle:
            def __init__(self, tracker_id, route, redis_client, interval):
                self.interval = interval

            async def run(self):
                await asyncio.Event().wait()

        manager = SimulationManager(redis)
        with patch("app.manager.SimVehicle", WaitingVehicle):
            await manager.start([1, 2], 30)
            first_tasks = dict(manager.tasks)
            await manager.start([2, 3], 45)

            self.assertEqual(manager.status()["trackerIds"], [2, 3])
            self.assertIs(manager.tasks[2], first_tasks[2])
            self.assertEqual(manager.vehicles[2].interval, 45)
            self.assertIn(("tracker:live", 1), redis.removed)
            self.assertIn(("tracker:1:loc",), redis.deleted)
            await manager.stop()

        self.assertEqual(manager.status()["trackerIds"], [])
