"""Ordered startup hooks.

Modules register the operations they need at startup with a priority; the
application runs them in ascending priority order (ties broken by name) when it
starts. Reference priorities (PIANO.md §2, "Architettura"): Alembic migrations
= 10, load and validate the ingredient catalog = 20, re-parse the recipe lines if
the catalog or the parser changed = 25.

Example::

    from app.lifecycle import startup_hook

    @startup_hook(priority=20, name="catalog.load")
    def load_catalog() -> None:
        ...

Hooks may be plain or ``async`` functions. A failing hook stops the startup.
"""

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

HookFn = Callable[[], None] | Callable[[], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class StartupHook:
    priority: int
    name: str
    fn: HookFn


class HookRegistry:
    """Collection of startup hooks, keyed by name (re-registering a name replaces it)."""

    def __init__(self) -> None:
        self._hooks: dict[str, StartupHook] = {}

    def register(self, priority: int, name: str, fn: HookFn) -> None:
        self._hooks[name] = StartupHook(priority=priority, name=name, fn=fn)

    def ordered(self) -> list[StartupHook]:
        return sorted(self._hooks.values(), key=lambda h: (h.priority, h.name))

    async def run_all(self) -> list[str]:
        """Run every hook in order and return the names of the hooks that ran."""
        ran: list[str] = []
        for hook in self.ordered():
            result = hook.fn()
            if inspect.isawaitable(result):
                await result
            ran.append(hook.name)
        return ran


# The registry used by the application.
registry = HookRegistry()


def startup_hook(priority: int, name: str) -> Callable[[HookFn], HookFn]:
    """Decorator that registers ``fn`` in the application registry."""

    def decorator(fn: HookFn) -> HookFn:
        registry.register(priority, name, fn)
        return fn

    return decorator
