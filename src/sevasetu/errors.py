"""Expected service errors safe to disclose to an authenticated caller."""
class ServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code, self.message = code, message
        super().__init__(message)
