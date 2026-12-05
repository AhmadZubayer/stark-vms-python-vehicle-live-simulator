import os
from zoneinfo import ZoneInfo

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD") or None
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_SSL = os.getenv("REDIS_SSL", "false").lower() == "true"

SIM_API_KEY = os.environ["SIM_API_KEY"]
AUTO_STOP_SECONDS = int(os.getenv("AUTO_STOP_SECONDS", "90"))

LOC_TTL = 180
TRAIL_TTL = 7200
TRAIL_MAX = 50
IDLE_SPEED_KMH = 2.0
TIME_ZONE = os.getenv("TIME_ZONE", "Asia/Dhaka")
TIMEZONE = ZoneInfo(TIME_ZONE)
