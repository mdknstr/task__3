"""Дубль модели для тестов без сети.

Отдаёт заранее заданные ответы по очереди. Этого хватает, чтобы проверить всё,
что контролирует код: порядок вызовов, состояние, гейты, повторы, очередь.
Качество ответов настоящей модели проверяют тесты с меткой online.
"""

import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def call(name: str, **args: Any) -> AIMessage:
    """Ответ модели с одним предложением вызвать инструмент."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:8]}"}])


def say(text: str) -> AIMessage:
    return AIMessage(content=text)


class ScriptedChatModel(BaseChatModel):
    script: list[AIMessage]
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        if self.calls >= len(self.script):
            raise AssertionError("сценарий дубля модели закончился раньше, чем агент остановился")
        message = self.script[self.calls]
        self.calls += 1
        return ChatResult(generations=[ChatGeneration(message=message)])
