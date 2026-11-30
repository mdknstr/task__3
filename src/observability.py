"""Локальная трассировка и метрики запуска.

Langfuse подключается отдельно и только если заданы ключи. Этот модуль работает
всегда, поэтому метрики и события видны и в тестах, и без доступа в сеть.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

_SENSITIVE = ("credential", "password", "secret", "token", "api_key", "authorization")


def redact(value: Any) -> Any:
    """Заменяет значения чувствительных ключей, чтобы секреты не попадали в события."""
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if any(mark in str(key).lower() for mark in _SENSITIVE) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


@dataclass
class RunMetrics:
    model_calls: int = 0
    tool_calls: int = 0
    tool_errors: int = 0
    child_agent_calls: int = 0


@dataclass
class Tracer:
    metrics: RunMetrics = field(default_factory=RunMetrics)
    events: list[dict] = field(default_factory=list)

    def emit(self, event: str, **details: Any) -> None:
        self.events.append({"event": event, **redact(details)})

    def reset(self) -> None:
        self.metrics = RunMetrics()
        self.events.clear()

    def summary(self) -> dict:
        return asdict(self.metrics)


tracer = Tracer()
