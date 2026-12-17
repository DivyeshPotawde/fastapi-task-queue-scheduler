
import importlib
from datetime import datetime, timedelta, timezone

import pytest

from app.models import TaskCreate
from app.exceptions import InvalidPriorityException


task_manager_module = importlib.import_module("app.task_manager")


# Fake Redis: keeps test data separate from actual Redis
class FakeRedis:

    def __init__(self):
        self.data = {}
        self.sets = {}

    def set(self, key, value):
        self.data[key] = value

    def get(self, key):
        return self.data.get(key)

    def sadd(self, key, value):
        self.sets.setdefault(key, set()).add(value)

    def smembers(self, key):
        return self.sets.get(key, set())


# Create a fresh TaskManager for every test
@pytest.fixture
def manager(monkeypatch):

    fake_redis = FakeRedis()

    monkeypatch.setattr(
        task_manager_module,
        "redis_client",
        fake_redis
    )

    return task_manager_module.TaskManager()


# TEST 1: Task creation
def test_create_task(manager):

    task = manager.create_task(
        TaskCreate(
            task_type="email",
            duration=5,
            priority="high"
        )
    )

    assert task["task_id"].startswith("task_")
    assert task["status"] == "pending"
    assert task["priority"] == "high"


# TEST 2: Invalid priority
def test_invalid_priority(manager):

    with pytest.raises(InvalidPriorityException):

        manager.create_task(
            TaskCreate(
                task_type="email",
                duration=5,
                priority="urgent"
            )
        )


# TEST 3: Cancel a pending task
def test_cancel_pending_task(manager):

    task = manager.create_task(
        TaskCreate(
            task_type="email",
            duration=5,
            priority="medium"
        )
    )

    cancelled_task = manager.cancel_task(task["task_id"])

    assert cancelled_task["status"] == "cancelled"


# TEST 4: Priority queue order
def test_priority_order(manager):

    manager.create_task(
        TaskCreate(task_type="HIGH_1", duration=3, priority="high")
    )

    manager.create_task(
        TaskCreate(task_type="LOW_1", duration=3, priority="low")
    )

    manager.create_task(
        TaskCreate(task_type="MEDIUM_1", duration=3, priority="medium")
    )

    manager.create_task(
        TaskCreate(task_type="HIGH_2", duration=3, priority="high")
    )

    execution_order = []

    for _ in range(4):

        task = manager.get_next_task()

        execution_order.append(task["task_type"])

        manager.task_queue.task_done()

    assert execution_order == [
        "HIGH_1",
        "HIGH_2",
        "MEDIUM_1",
        "LOW_1"
    ]


# TEST 5: Future scheduled task promotion
def test_scheduled_task_promotion(manager):

    future_time = datetime.now(timezone.utc) + timedelta(minutes=5)

    task = manager.create_task(
        TaskCreate(
            task_type="scheduled_email",
            duration=5,
            priority="high",
            scheduled_at=future_time
        )
    )

    # It should not enter the queue before its scheduled time
    assert manager.task_queue.qsize() == 0

    # Simulate that the scheduled time has arrived
    past_time = datetime.now(timezone.utc) - timedelta(seconds=1)

    manager.tasks[task["task_id"]]["scheduled_at"] = (
        past_time.isoformat()
    )

    manager.promote_scheduled_tasks()

    assert manager.task_queue.qsize() == 1

    promoted_task = manager.get_next_task()

    assert promoted_task["task_id"] == task["task_id"]
    assert promoted_task["status"] == "running"

    manager.task_queue.task_done()


# TEST 6: Retry mechanism
def test_retry_failed_task(manager):

    task = manager.create_task(
        TaskCreate(
            task_type="failure_test",
            duration=2,
            priority="high"
        )
    )

    for _ in range(4):
        manager.fail_task(task["task_id"], "Test error")

    failed_task = manager.get_task(task["task_id"])

    assert failed_task["retries"] == 4
    assert failed_task["status"] == "failed"


# TEST 7: Queue statistics
def test_queue_statistics(manager):

    task = manager.create_task(
        TaskCreate(
            task_type="report",
            duration=5,
            priority="medium"
        )
    )

    running_task = manager.get_next_task()
    manager.task_queue.task_done()

    manager.complete_task(task["task_id"], 4.5)

    stats = manager.queue_status()

    assert stats["total_tasks"] == 1
    assert stats["completed"] == 1
    assert stats["average_execution_time"] == 4.5
