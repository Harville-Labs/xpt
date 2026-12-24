"""The one place that catches every error, and makes it a value.

xpt calls code it didn't write, such as a test's `__repr__` or a constructor, which can raise
anything. It also runs inside other people's programs, where an error of its own must not
replace theirs. The caller of `attempt` gets the error and has to say what happens next.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Generic, ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Returned(Generic[T]):
    value: T


@dataclass(frozen=True, slots=True)
class Raised:
    error: Exception


def attempt(call: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> Returned[T] | Raised:
    """What `call` returned or raised. `KeyboardInterrupt` and `SystemExit` pass through."""
    try:
        return Returned(call(*args, **kwargs))
    except Exception as error:
        return Raised(error)
