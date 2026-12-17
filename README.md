# Background Task Queue & Job Scheduler

A production-shaped background job system built **from scratch** in Python — priority queues, a worker thread pool, future scheduling, automatic retries, and Redis persistence — exposed over a FastAPI REST API.

No Celery. No RQ. No APScheduler. The queue, the scheduler, and the worker pool are all implemented here, on top of the standard library.

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white">
  <img alt="Redis" src="https://img.shields.io/badge/Redis-8.1-DC382D?logo=redis&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-7%20passing-brightgreen">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
</p>

---

## Why this exists

Long-running work does not belong inside an HTTP request. Generating a report, processing a dataset, or sending a batch of email should return immediately and finish in the background.

This project is the smallest honest version of that idea: submit a task, get a `task_id` back instantly, and poll for its status while background workers do the actual work.

```
POST /tasks  ──▶  accepted in ~1ms, status: pending
                        │
                        ▼
               ┌──────────────────┐
               │  Priority Queue  │ ◀── scheduler promotes due tasks
               └────────┬─────────┘
                        │
        ┌───────────────┼───────────────┐
        ▼               ▼               ▼
    Worker 1        Worker 2        Worker 3      (never more than MAX_WORKERS)
        │               │               │
        └───────────────┴───────────────┘
                        ▼
                  Redis (survives restarts)
```

---

## Features

| | Capability | How it works |
|---|---|---|
| ⚡ | **Non-blocking submission** | The API enqueues and returns; execution happens on worker threads. |
| 🥇 | **Three-level priority** | `high → medium → low`, backed by `queue.PriorityQueue` with a monotonic tie-breaker so equal priorities stay FIFO. |
| 📊 | **Full status tracking** | `pending → running → completed / failed / cancelled`, with timestamps and measured execution time. |
| ⏰ | **Future scheduling** | Pass an ISO-8601 `scheduled_at`; a background scheduler thread promotes tasks the moment they come due. |
| 👷 | **Bounded concurrency** | A fixed thread pool guarantees the system never runs more tasks at once than `MAX_WORKERS`. |
| 🔁 | **Automatic retries** | Failed tasks are re-queued up to `MAX_RETRIES` times before being marked `failed`. |
| 💾 | **Crash recovery** | Tasks live in Redis. On restart, anything that was mid-flight is reset to `pending` and re-queued. |
| 📈 | **Queue statistics** | Live counts per status, queue depth, and average execution time. |
| 🛑 | **Cancellation** | Cancel a pending task, or interrupt a running one via a per-task `threading.Event`. |
| 🚦 | **Rate limiting** | Per-IP fixed window on submissions, enforced atomically with a Redis Lua script. |

---

## Quickstart

**Requirements:** Python 3.10+ and a running Redis instance.

```bash
git clone https://github.com/DivyeshPotawde/fastapi-task-queue-scheduler.git
cd fastapi-task-queue-scheduler

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Start Redis (Docker is the quickest route):

```bash
docker run -d -p 6379:6379 --name redis redis:8-alpine
```

Run the API:

```bash
uvicorn app.main:app --reload
```

Open the interactive docs at **http://127.0.0.1:8000/docs**.

> **Note:** workers wait `WORKER_START_DELAY` seconds (default `5`) before consuming, so a burst of tasks submitted right after startup is drained strictly by priority instead of by arrival order.

---

## API

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/tasks` | Add a task to the queue |
| `GET` | `/tasks` | List all tasks |
| `GET` | `/tasks/{task_id}` | Check a task's status |
| `DELETE` | `/tasks/{task_id}` | Cancel a pending or running task |
| `GET` | `/queue/status` | Queue depth and statistics |
| `GET` | `/health` | Health check (includes Redis connectivity) |

### Submit a task

```http
POST /tasks
Content-Type: application/json
```

```json
{
  "task_type": "data_processing",
  "duration": 5,
  "priority": "high",
  "scheduled_at": null
}
```

```json
{
  "message": "Task created successfully",
  "task_id": "task_9f2c1ab4de",
  "status": "pending"
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `task_type` | string | yes | Free-form label for the work being done. |
| `duration` | float | yes | Simulated work time in seconds. Must be `> 0`. |
| `priority` | string | no | `high`, `medium`, or `low`. Defaults to `medium`. |
| `scheduled_at` | ISO-8601 datetime | no | Run at or after this time. `null` means run now. Naive values are treated as UTC. |

### Check status

```http
GET /tasks/task_9f2c1ab4de
```

```json
{
  "task_id": "task_9f2c1ab4de",
  "task_type": "data_processing",
  "duration": 5,
  "priority": "high",
  "status": "completed",
  "scheduled_at": null,
  "created_at": "2026-12-17T09:14:02.118374+00:00",
  "started_at": "2026-12-17T09:14:07.126901+00:00",
  "completed_at": "2026-12-17T09:14:12.131508+00:00",
  "execution_time": 5.0,
  "result": "Task completed successfully",
  "error": null,
  "retries": 0
}
```

### Schedule for later

```json
{
  "task_type": "report_generation",
  "duration": 3,
  "priority": "medium",
  "scheduled_at": "2026-12-18T15:30:00Z"
}
```

The task is stored as `pending` but kept **out** of the queue until its time arrives. The scheduler thread polls every `SCHEDULER_CHECK_INTERVAL` seconds and promotes everything that is due, sorted by priority. Execution may begin slightly after the scheduled time if all workers are busy — by design.

### Queue statistics

```http
GET /queue/status
```

```json
{
  "total_tasks": 12,
  "pending": 2,
  "running": 3,
  "completed": 6,
  "failed": 1,
  "cancelled": 0,
  "queue_size": 2,
  "average_execution_time": 4.17
}
```

### Error responses

| Status | When |
|---|---|
| `400` | Priority is not one of `high` / `medium` / `low` |
| `404` | `task_id` does not exist |
| `409` | Task cannot be cancelled in its current state (already finished) |
| `422` | Request body fails validation (e.g. `duration <= 0`) |
| `429` | Submission rate limit exceeded; includes a `Retry-After` header |
| `503` | Redis is unreachable (`/health` only) |

---

## How it works

### Priority ordering

Tasks are pushed onto a `PriorityQueue` as a tuple:

```python
(priority_rank, sequence_number, task_id)
```

`priority_rank` comes from `PRIORITY_MAP` (`high=1`, `medium=2`, `low=3`), so lower sorts first. `sequence_number` is a monotonically increasing counter from `itertools.count()`. It breaks ties deterministically, which gives FIFO ordering *within* a priority level and avoids comparing dicts.

Given tasks submitted as `A(low) → B(high) → C(medium) → D(high)`, the execution order is **B → D → C → A**.

One caveat worth stating plainly: **priority only decides order among tasks that are waiting at the same time.** If a worker is free when a low-priority task arrives, it starts immediately — there is nothing to compare it against yet. Priority is not a promise that a high task submitted later will preempt a low task already running. This is why `WORKER_START_DELAY` exists, and why the ordering test saturates the pool before asserting.

### Two locks, two jobs

- `self.lock` guards the task dictionary and all status mutations.
- `self.batch_lock` is held while the scheduler promotes a batch of due tasks, and briefly by workers when they pop. Without it, a worker could grab the first promoted task while the rest of a higher-priority batch is still being inserted, producing out-of-order execution.

### Stale entries

Cancelled tasks are not removed from the heap. When a worker pops an entry whose status is no longer `pending`, it discards it and loops for the next one. This keeps cancellation O(1) instead of rebuilding the heap.

### Cancelling running work

Each running task gets a `threading.Event`. Simulated work is `event.wait(duration)` rather than `time.sleep(duration)` — so a cancel request wakes the worker immediately instead of waiting out the remaining duration.

### Retries

`fail_task` increments `retries` and puts the task back on the queue while `retries <= MAX_RETRIES`. Once exhausted, the status becomes `failed` and the last error message is retained.

### Persistence

Each task is serialised to JSON under `task:<task_id>`, and every id is tracked in a Redis set named `all_tasks`. On startup `load_tasks()` rehydrates everything; tasks caught in `running` are rewound to `pending` and re-queued, so an ungraceful shutdown does not silently drop work.

### Rate limiting

`POST /tasks` is throttled per client IP. The counter increment and its TTL are applied in a single Lua script so the check is atomic — doing `INCR` then `EXPIRE` as two round trips leaves a window where a crash between them strands a key with no expiry. Clients over the limit get `429` plus a `Retry-After` header derived from the key's remaining TTL.

---

## Configuration

All settings read from environment variables with local-dev defaults. Copy `.env.example` to `.env` for your own values — `.env` is git-ignored, so credentials never reach the repository.

| Variable | Default | Description |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string. Use `redis://:<password>@host:port/db` when auth is enabled. |
| `MAX_WORKERS` | `3` | Hard ceiling on concurrent task execution. |
| `MAX_RETRIES` | `3` | Retry attempts before a task is marked `failed`. |
| `SCHEDULER_CHECK_INTERVAL` | `1` | Seconds between scheduler polls. |
| `WORKER_START_DELAY` | `5` | Grace period before workers start consuming. |
| `RATE_LIMIT_MAX_REQUESTS` | `10` | Submissions allowed per IP per window. |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Length of the rate-limit window. |

---

## Tests

```bash
pytest -v
```

```
tests/test_tasks.py::test_create_task                PASSED [ 14%]
tests/test_tasks.py::test_invalid_priority           PASSED [ 28%]
tests/test_tasks.py::test_cancel_pending_task        PASSED [ 42%]
tests/test_tasks.py::test_priority_order             PASSED [ 57%]
tests/test_tasks.py::test_scheduled_task_promotion   PASSED [ 71%]
tests/test_tasks.py::test_retry_failed_task          PASSED [ 85%]
tests/test_tasks.py::test_queue_statistics           PASSED [100%]

============================== 7 passed in 0.32s ==============================
```

The suite covers task creation, priority validation, cancellation, strict priority ordering, scheduled-task promotion, retry exhaustion, and statistics. Redis is swapped for an in-memory `FakeRedis` via `monkeypatch`, so tests need no running server and leave no state behind.

---

## Project structure

```text
.
├── app/
│   ├── __init__.py
│   ├── config.py          # Environment-driven settings
│   ├── exceptions.py      # Domain exceptions mapped to HTTP codes
│   ├── main.py            # FastAPI app, routes, lifespan, error handlers
│   ├── models.py          # Pydantic schemas + TaskStatus enum
│   ├── rate_limiter.py    # Atomic per-IP throttle (Redis Lua)
│   ├── redis_client.py    # Redis connection and health probe
│   ├── scheduler.py       # Background thread promoting due tasks
│   ├── task_manager.py    # Core: priority queue, state machine, persistence
│   └── worker.py          # Worker thread pool
├── tests/
│   └── test_tasks.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Tech stack

Python · FastAPI · Pydantic · Uvicorn · Redis · `threading` · `queue.PriorityQueue` · `itertools.count` · Pytest

---

## License

[MIT](LICENSE)
