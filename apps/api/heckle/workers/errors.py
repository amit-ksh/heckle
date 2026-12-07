"""Errors that can be safely stored in arq job results."""

from heckle.llm.client import LLMRefusal


class JobError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message, status_code)
        self.message = message
        self.status_code = status_code

    def __str__(self) -> str:
        return self.message

    @classmethod
    def from_exception(cls, exc: Exception, message: str) -> "JobError":
        code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        if isinstance(exc, LLMRefusal):
            message = "The model did not return a usable response. Try again."
        elif code == 429:
            message = "The provider is rate limited. Try again later."
        elif isinstance(code, int) and 500 <= code < 600:
            message = "The provider is temporarily unavailable. Try again later."
        elif isinstance(code, int) and 400 <= code < 500:
            message = "The provider rejected the request."
        return cls(message, code if isinstance(code, int) else None)
