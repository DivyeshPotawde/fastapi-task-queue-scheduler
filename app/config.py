"""Application configuration.

Every value falls back to a safe local-development default, so the project
runs out of the box. Anything environment specific (especially a Redis URL
that contains a password) should be supplied through environment variables
instead of being hard-coded here. See `.env.example` for the full list.
"""

import os

# ---- Redis ----
# Format with auth: redis://:<password>@<host>:<port>/<db>
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

QUEUE_NAME = os.getenv("QUEUE_NAME", "task_queue")
TASK_STORAGE = os.getenv("TASK_STORAGE", "tasks")

# ---- Concurrency ----
# Upper bound on tasks executing at the same time.
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "3"))

# ---- Reliability ----
# A failed task is re-queued until this many retries are exhausted.
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

# ---- Scheduling ----
# Seconds between scheduler polls for tasks whose `scheduled_at` is due.
SCHEDULER_CHECK_INTERVAL = float(os.getenv("SCHEDULER_CHECK_INTERVAL", "1"))

# Grace period before workers begin consuming, so a burst of tasks submitted
# right after startup is ordered by priority rather than arrival time.
WORKER_START_DELAY = float(os.getenv("WORKER_START_DELAY", "5"))

# ---- Rate limiting ----
# Fixed window applied per client IP on POST /tasks.
RATE_LIMIT_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "10"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

# ---- Priority ----
# Lower number wins: high -> medium -> low.
PRIORITY_MAP = {
    "high": 1,
    "medium": 2,
    "low": 3,
}
