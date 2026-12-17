
class TaskNotFoundException(Exception):
    def __init__(self, task_id):
        self.task_id = task_id
        self.message = f"Task {task_id} not found"
        super().__init__(self.message)


class TaskAlreadyRunningException(Exception):
    def __init__(self, task_id):
        self.message = f"Task {task_id} is already running"
        super().__init__(self.message)


class InvalidPriorityException(Exception):
    def __init__(self, priority):
        self.message = f"Invalid priority: {priority}"
        super().__init__(self.message)


class TaskCancellationException(Exception):
    def __init__(self, task_id):
        self.message = f"Task {task_id} cannot be cancelled"
        super().__init__(self.message)
