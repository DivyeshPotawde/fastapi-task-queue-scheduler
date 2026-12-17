
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.models import TaskCreate
from app.task_manager import task_manager
from app.worker import start_workers, stop_workers
from app.scheduler import scheduler
from app.redis_client import check_redis_connection
from app.rate_limiter import check_task_rate_limit
from app.exceptions import (
    TaskNotFoundException,
    InvalidPriorityException,
    TaskCancellationException
)


# Start background workers and scheduler when API starts
@asynccontextmanager
async def lifespan(app: FastAPI):
    start_workers()     #config no of workers start
    scheduler.start()    #thread sart

    yield       #fast ap can accept connections

    # Stop background threads when API shuts down
    scheduler.stop()
    stop_workers()


app = FastAPI(
    title="Background Task Queue & Job Scheduler",
    description="A Redis-backed task queue with priority handling, retries and scheduling.",
    version="1.0.0",
    lifespan=lifespan
)


# Custom exception handlers
@app.exception_handler(TaskNotFoundException)
async def task_not_found_handler(request: Request, exc: TaskNotFoundException):
    return JSONResponse(
        status_code=404,
        content={"error": exc.message}
    )


@app.exception_handler(InvalidPriorityException)
async def invalid_priority_handler(request: Request, exc: InvalidPriorityException):
    return JSONResponse(
        status_code=400,
        content={"error": exc.message}
    )


@app.exception_handler(TaskCancellationException)
async def cancellation_handler(request: Request, exc: TaskCancellationException):
    return JSONResponse(
        status_code=409,
        content={"error": exc.message}
    )

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"error": "An unexpected internal server error occurred"}
    )

# Home endpoint
@app.get("/")
def home():
    return {"message": "Background Task Queue API is running"}


# Redis health check
@app.get("/health")
def health_check():
    if check_redis_connection():
        return {"status": "healthy", "redis": "connected"}

    return JSONResponse(
        status_code=503,
        content={"status": "unhealthy", "redis": "disconnected"}
    )


# Create a new task
@app.post("/tasks", status_code=201)
def create_task(task_data: TaskCreate, request: Request):

    # Throttle submissions per client IP before doing any work.
    check_task_rate_limit(request.client.host if request.client else "unknown")

    task = task_manager.create_task(task_data)

    return {
        "message": "Task created successfully",
        "task_id": task["task_id"],
        "status": task["status"]
    }


# Get all tasks
@app.get("/tasks")
def get_all_tasks():
    return task_manager.list_tasks()


# Get a task by ID
@app.get("/tasks/{task_id}")
def get_task(task_id: str):
    return task_manager.get_task(task_id)


# Cancel a pending task
@app.delete("/tasks/{task_id}")
def cancel_task(task_id: str):
    task = task_manager.cancel_task(task_id)

    return {
        "message": "Task cancelled successfully",
        "task_id": task["task_id"],
        "status": task["status"]
    }


# Get queue statistics
@app.get("/queue/status")
def get_queue_status():
    return task_manager.queue_status()
