class AppError(Exception):
    """An error with a stable code and a message that is safe to show the student."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
