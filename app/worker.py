
import time
import threading

from app.task_manager import task_manager
from app.config import MAX_WORKERS, WORKER_START_DELAY


class Worker(threading.Thread):

    def __init__(self, worker_id):
        super().__init__(daemon=True)
        self.worker_id = worker_id
        self.running = True

    def run(self):

        print(f"Worker {self.worker_id} started")
        print(f"Worker {self.worker_id} is waiting for tasks...")

        # Grace period so a burst of tasks submitted right after startup is
        # drained in priority order rather than arrival order.
        time.sleep(WORKER_START_DELAY)

        while self.running:

            task = task_manager.get_next_task()

            if task is None:
                continue

            task_id = task["task_id"]

            print(
                f"Worker {self.worker_id} executing "
                f"{task_id} | Priority: {task['priority']}"
            )

            start_time = time.time()

            try:
                # Simulate task execution
                cancel_event = task_manager.cancel_events[task_id]

                was_cancelled = cancel_event.wait(task["duration"])

                if was_cancelled:
                    print(f"Worker {self.worker_id} cancelled {task_id}")
                    continue

                execution_time = time.time() - start_time

                task_manager.complete_task(
                    task_id,
                    execution_time
                )

                print(
                    f"Worker {self.worker_id} completed "
                    f"{task_id}"
                )

            except Exception as error:

                task_manager.fail_task(task_id, error)

                print(
                    f"Worker {self.worker_id} failed "
                    f"{task_id}: {error}"
                )

            finally:
                with task_manager.lock:
                    task_manager.cancel_events.pop(task_id, None)

                task_manager.task_queue.task_done()


workers = []


def start_workers():

    for i in range(MAX_WORKERS):

        worker = Worker(i + 1)

        worker.start()

        workers.append(worker)


def stop_workers():

    for worker in workers:

        worker.running = False
