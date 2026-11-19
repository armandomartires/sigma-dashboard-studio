"""Safe HTTP errors shared by operator and agent protocols."""

class StudioError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
