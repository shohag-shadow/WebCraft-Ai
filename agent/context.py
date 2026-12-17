"""Request-scoped runtime context shared by the manager graph and its tools."""

import contextvars
from typing import Any

# The LangGraph checkpointer used by the active manager run. Tools use it to
# compile their subgraphs with checkpointing so a retry resumes from the last
# completed node instead of re-running the whole subgraph.
_active_checkpointer: contextvars.ContextVar[Any] = contextvars.ContextVar(
    "active_checkpointer", default=None
)


def set_active_checkpointer(checkpointer: Any) -> contextvars.Token:
    return _active_checkpointer.set(checkpointer)


def reset_active_checkpointer(token: contextvars.Token) -> None:
    _active_checkpointer.reset(token)


def get_active_checkpointer() -> Any:
    return _active_checkpointer.get()
