import threading
import time

from app.task_manager import task_manager
from app.config import SCHEDULER_CHECK_INTERVAL


class TaskScheduler(threading.Thread):

    def __init__(self):
        super().__init__(daemon=True)
        self.running = True

    def run(self):
        print("Scheduler started")

        while self.running:
            try:
                task_manager.promote_scheduled_tasks()
            except Exception as error:
                print(f"Scheduler error: {error}")

            time.sleep(SCHEDULER_CHECK_INTERVAL)

    def stop(self):
        self.running = False


scheduler = TaskScheduler()