
import json
import uuid

from datetime import datetime, timezone
from queue import PriorityQueue
from threading import Lock, Event
from itertools import count

from app.config import PRIORITY_MAP, MAX_RETRIES
from app.models import TaskStatus
from app.redis_client import redis_client

from app.exceptions import (
    TaskNotFoundException,
    InvalidPriorityException,
    TaskCancellationException
)


class TaskManager:

    def __init__(self):
        self.task_queue = PriorityQueue()
        self.tasks = {}
        self.lock = Lock()
        self.batch_lock = Lock()
        self.sequence = count()
        self.queued_ids = set()
        self.cancel_events = {}

        self.load_tasks()

    # Save task data in Redis
    def save_task(self, task):
        redis_client.set(
            f"task:{task['task_id']}",
            json.dumps(task)
        )

        redis_client.sadd("all_tasks", task["task_id"])

    # again Load in memory previously saved tasks from Redis- hint cltr c
    def load_tasks(self):       

        for task_id in redis_client.smembers("all_tasks"):

            data = redis_client.get(f"task:{task_id}")

            if not data:
                continue

            task = json.loads(data)

            # Recover interrupted tasks after restart
            if task["status"] == TaskStatus.RUNNING.value:
                task["status"] = TaskStatus.PENDING.value
                task["started_at"] = None
                self.save_task(task)

            self.tasks[task_id] = task

            if task["status"] == TaskStatus.PENDING.value:

                scheduled_at = task.get("scheduled_at")

                if not scheduled_at or datetime.fromisoformat(
                    scheduled_at
                ) <= datetime.now(timezone.utc):

                    self.enqueue(task)

    # Add task to priority queue
    def enqueue(self, task):

        task_id = task["task_id"]

        if task_id not in self.queued_ids:

            priority = PRIORITY_MAP[task["priority"]]

            self.task_queue.put(
                (priority, next(self.sequence), task_id)
            )

            self.queued_ids.add(task_id)
#Iska main purpose hai user ki API request ko ek complete task dictionary mein convert karna, jise hum memory aur Redis mein store kar sakein aur eventually worker execute kar sake.
    # Create a new task
    def create_task(self, task_data):

        priority = task_data.priority.lower()

        if priority not in PRIORITY_MAP:
            raise InvalidPriorityException(priority)

        now = datetime.now(timezone.utc)

        scheduled_at = task_data.scheduled_at

        if scheduled_at:

            if scheduled_at.tzinfo is None:
                scheduled_at = scheduled_at.replace(
                    tzinfo=timezone.utc
                )

            else:
                scheduled_at = scheduled_at.astimezone(
                    timezone.utc
                )

        task_id = f"task_{uuid.uuid4().hex[:10]}"

        task = {
            "task_id": task_id,
            "task_type": task_data.task_type,
            "duration": task_data.duration,
            "priority": priority,
            "status": TaskStatus.PENDING.value,
            "scheduled_at": (
                scheduled_at.isoformat()
                if scheduled_at else None
            ),
            "created_at": now.isoformat(),
            "started_at": None,
            "completed_at": None,
            "execution_time": None,
            "result": None,
            "error": None,
            "retries": 0
        }

        with self.lock:

            self.tasks[task_id] = task
            self.save_task(task)

            if not scheduled_at or scheduled_at <= now:
                self.enqueue(task)

        return task

    # Get next task based on priority
    
    def get_next_task(self):

        while True:

            # Wait while scheduler is adding a batch of tasks
            with self.batch_lock:

                try:
                    _, _, task_id = self.task_queue.get(timeout=1)

                except Exception:
                    return None

            with self.lock:

                self.queued_ids.discard(task_id)

                task = self.tasks.get(task_id)

                if (
                    not task
                    or task["status"] != TaskStatus.PENDING.value
                ):
                    self.task_queue.task_done()
                    continue

                task["status"] = TaskStatus.RUNNING.value

                task["started_at"] = datetime.now(
                    timezone.utc
                ).isoformat()
                self.cancel_events[task_id] = Event()

                self.save_task(task)

                return task


    # Mark task as completed
    def complete_task(self, task_id, execution_time):

        with self.lock:

            task = self.tasks[task_id]

            task["status"] = TaskStatus.COMPLETED.value

            task["execution_time"] = round(
                execution_time, 2
            )

            task["completed_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            task["result"] = "Task completed successfully"

            self.save_task(task)

    # Retry failed tasks
    def fail_task(self, task_id, error):

        with self.lock:

            task = self.tasks[task_id]

            task["retries"] += 1
            task["error"] = str(error)

            if task["retries"] <= MAX_RETRIES:

                task["status"] = TaskStatus.PENDING.value

                self.save_task(task)
                self.enqueue(task)

            else:

                task["status"] = TaskStatus.FAILED.value

                task["completed_at"] = datetime.now(
                    timezone.utc
                ).isoformat()

                self.save_task(task)

    # Cancel a pending task
   # Cancel a pending or running task
    def cancel_task(self, task_id):

        with self.lock:

            task = self.tasks.get(task_id)

            if not task:
                raise TaskNotFoundException(task_id)

            if task["status"] == TaskStatus.PENDING.value:

                task["status"] = TaskStatus.CANCELLED.value

            elif task["status"] == TaskStatus.RUNNING.value:

                cancel_event = self.cancel_events.get(task_id)

                if cancel_event:
                    cancel_event.set()

                task["status"] = TaskStatus.CANCELLED.value

            else:
                raise TaskCancellationException(task_id)

            task["completed_at"] = datetime.now(timezone.utc).isoformat()

            self.save_task(task)

            return task

    # Get task using ID
    def get_task(self, task_id):

        with self.lock:

            task = self.tasks.get(task_id)

            if not task:
                raise TaskNotFoundException(task_id)

            return task

    # Get all tasks
    def list_tasks(self):

        with self.lock:
            return list(self.tasks.values())

    # Promote scheduled tasks when their time arrives
    
    
    def promote_scheduled_tasks(self):

        # Get current UTC time
        now = datetime.now(timezone.utc)

        # Prevent workers from picking tasks during batch promotion
        with self.batch_lock:

            with self.lock:

                due_tasks = []

                # Find all tasks whose scheduled time has arrived
                for task in self.tasks.values():

                    if task["status"] != TaskStatus.PENDING.value:
                        continue

                    scheduled_at = task.get("scheduled_at")

                    if scheduled_at and datetime.fromisoformat(
                        scheduled_at
                    ) <= now:

                        due_tasks.append(task)

                # Sort tasks: HIGH -> MEDIUM -> LOW
                due_tasks.sort(
                    key=lambda task: PRIORITY_MAP[task["priority"]]
                )

                # Add all due tasks to the priority queue
                for task in due_tasks:

                    task["scheduled_at"] = None

                    self.save_task(task)
                    self.enqueue(task)

        now = datetime.now(timezone.utc)

    # Get queue statistics
    def queue_status(self):

        with self.lock:

            completed_tasks = [
                task for task in self.tasks.values()
                if task["status"] == "completed"
            ]

            execution_times = [
                task["execution_time"]
                for task in completed_tasks
                if task["execution_time"] is not None
            ]

            average_execution_time = (
                round(
                    sum(execution_times) / len(execution_times),
                    2
                )
                if execution_times else 0
            )

            return {
                "total_tasks": len(self.tasks),

                "pending": sum(
                    t["status"] == "pending"
                    for t in self.tasks.values()
                ),

                "running": sum(
                    t["status"] == "running"
                    for t in self.tasks.values()
                ),

                "completed": len(completed_tasks),

                "failed": sum(
                    t["status"] == "failed"
                    for t in self.tasks.values()
                ),

                "cancelled": sum(
                    t["status"] == "cancelled"
                    for t in self.tasks.values()
                ),

                "queue_size": self.task_queue.qsize(),

                "average_execution_time": average_execution_time
            }


# Create one shared TaskManager instance
task_manager = TaskManager()
