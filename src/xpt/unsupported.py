from __future__ import annotations

from xpt.path import Path, format_path

REGISTER = "Register its class with xpt.register or expect a field of it instead."


class UnsupportedValue(TypeError):
    def __init__(self, path: Path, reason: str, hint: str = REGISTER) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"{format_path(path)} {reason}; xpt cannot record it. {hint}")


def type_name(cls: type) -> str:
    return f"{cls.__module__}:{cls.__qualname__}"
