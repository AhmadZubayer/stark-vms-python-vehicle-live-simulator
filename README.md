# GPS Vehicle Simulator

FastAPI service that simulates tracker positions and publishes location, statistics,
and route history to Redis. It uses tracker IDs only; it does not connect to the
vehicle database.

## Configuration

Copy `.env.example` to `.env` and set:

- `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, `REDIS_DB`, and `REDIS_SSL` to
  the Redis instance Java uses. `REDIS_DB` must match Java's Redis database.
- `SIM_API_KEY` to the same value configured as Java's `SIMULATOR_KEY`.

For Docker Compose, `REDIS_HOST` is set to the bundled `redis` service. Compose
requires `REDIS_PASSWORD` and `SIM_API_KEY` in `.env`.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --env-file .env --host 0.0.0.0 --port 8001 --workers 1
```

Use one worker only: the simulation task state is held in memory.

## Run with Docker Compose

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Change both placeholder values in `.env` before exposing the service. The
simulator listens on port `8001`; Redis is published on port `6379` for local
development.

## API

All endpoints except `/health` require the `X-Sim-Key` header.

- `POST /simulation/start`: `{"trackerIds":[1,2,3],"intervalSeconds":60}`
- `POST /simulation/keepalive`
- `POST /simulation/stop`
- `GET /simulation/status`
- `GET /health`

The simulator writes `tracker:{id}:loc` hashes, `tracker:{id}:stats` hashes,
`tracker:{id}:trail` lists, and the `tracker:live` set. Location data expires
after 180 seconds, trails after 2 hours, and daily statistics expire at the next
midnight in the configured `TIME_ZONE` (default `Asia/Dhaka`).
