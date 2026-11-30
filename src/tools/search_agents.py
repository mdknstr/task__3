"""Дочерние агенты поиска.

Управляющий агент сам рейсы и отели не ищет. Он передаёт узкое поручение
дочернему агенту, у которого один инструмент и свой лимит шагов, и получает
обратно текст. Общего состояния у родителя и ребёнка нет.
"""

from functools import cache
from typing import Annotated

from langchain.agents import create_agent
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.prebuilt import InjectedState

from src.llm import get_cheap_llm
from src.observability import tracer
from src.tools.providers import find_hotel, find_tickets

CHILD_STEP_LIMIT = 6
CHILD_READ_RETRIES = 2

_SEARCH_PROMPT = """You are a narrow {subject}-search assistant. You only search {subject}s.
You don't discuss {other}s, destination choice, or booking. Use the {tool_name} tool with
whatever trip details you're given. If a critical detail is missing (destination or dates),
ask one short clarifying question instead of guessing. Once you have results, report them
concisely. If a search comes back saying it's temporarily unavailable, you may try it again
once yourself if you think the issue could be transient. Otherwise tell the traveler it's
not available right now."""


def _retry_message(exc: BaseException) -> str:
    return f"Search failed after retries ({exc}). Temporarily unavailable."


def _build_child(search_tool, subject: str, other: str, model=None):
    return create_agent(
        model or get_cheap_llm(),
        tools=[search_tool],
        system_prompt=_SEARCH_PROMPT.format(subject=subject, other=other, tool_name=search_tool.name),
        middleware=[
            ToolRetryMiddleware(max_retries=CHILD_READ_RETRIES, tools=[search_tool.name], on_failure=_retry_message)
        ],
    )


@cache
def flights_agent():
    return _build_child(find_tickets, subject="flight", other="hotel")


@cache
def hotels_agent():
    return _build_child(find_hotel, subject="hotel", other="flight")


def verify_child_result(messages: list, expected_tool: str) -> tuple[bool, str]:
    """Решает, можно ли доверять ответу дочернего агента. Возвращает (ok, причина).

    Проверяет:
      1. источник: среди сообщений есть успешный ToolMessage от expected_tool
         (исключение — уточняющий вопрос без вызова инструмента);
      2. автор: ребёнок не вызывал инструменты, которых ему не выдавали;
      3. факты: итоговый ответ не пустой.
    """
    # 0. Ошибка инструмента — сразу отказ
    if any(isinstance(m, ToolMessage) and m.status == "error" for m in messages):
        return False, "child tool error"

    # 2. Автор: ребёнок не вызывал инструменты, которых ему не выдавали
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                if tc["name"] != expected_tool:
                    return False, f"unauthorized tool: {tc['name']}"

    # 1. Источник: ищем успешный ToolMessage от expected_tool
    found = any(
        isinstance(m, ToolMessage)
        and m.name == expected_tool
        and m.status == "success"
        for m in messages
    )

    # Исключение: уточняющий вопрос без вызова инструмента — это допустимое
    # поведение ребёнка, но родитель не должен считать это результатом поиска.
    if not found:
        last = messages[-1] if messages else None
        is_clarifying = (
            isinstance(last, AIMessage)
            and not last.tool_calls
            and last.content
        )
        #if is_clarifying:
        #    return True, "clarifying question"
        return False, "no tool response"

    # 3. Факты: итоговый ответ не пустой
    last = messages[-1]
    if not (isinstance(last, AIMessage) and last.content and last.content.strip()):
        return False, "empty answer"

    return True, "ok"


async def _delegate(agent, request: str, expected_tool: str, parent_tool: str, tool_call_id: str) -> ToolMessage:
    tracer.metrics.child_agent_calls += 1
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": request}]},
        config={"recursion_limit": CHILD_STEP_LIMIT},
    )
    ok, reason = verify_child_result(result["messages"], expected_tool)
    tracer.emit("child.finished", child=parent_tool, ok=ok, reason=reason)
    return ToolMessage(
        content=result["messages"][-1].content,
        status="success" if ok else "error",
        tool_call_id=tool_call_id,
        name=parent_tool,
    )


def _no_destination(parent_tool: str, tool_call_id: str) -> ToolMessage:
    return ToolMessage(
        content="Rejected: no destination confirmed yet. Call confirm_destination first.",
        status="error",
        tool_call_id=tool_call_id,
        name=parent_tool,
    )


@tool
async def search_flights(
    request: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    destination: Annotated[str | None, InjectedState("destination")] = None,
) -> ToolMessage:
    """Delegate to a specialized flight-search agent. Pass the trip details you have so far
    (destination, dates, party size, budget) as `request`. It may return concrete flight
    options, or a clarifying question if something critical is missing."""
    if not destination:
        return _no_destination("search_flights", tool_call_id)
    return await _delegate(flights_agent(), request, "find_tickets", "search_flights", tool_call_id)


@tool
async def search_hotels(
    request: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    destination: Annotated[str | None, InjectedState("destination")] = None,
) -> ToolMessage:
    """Delegate to a specialized hotel-search agent. Pass the trip details you have so far
    (destination, dates, party size, budget) as `request`. It may return concrete hotel
    options, or a clarifying question if something critical is missing."""
    if not destination:
        return _no_destination("search_hotels", tool_call_id)
    return await _delegate(hotels_agent(), request, "find_hotel", "search_hotels", tool_call_id)
