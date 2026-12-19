"""Domain errors returned to the assistant as structured tool errors."""


class ToolError(Exception):
    """A refusal or failure that is safe to show to the model."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}
