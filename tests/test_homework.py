"""Тесты к заданиям из README. В исходном шаблоне они падают.

Когда оба задания сделаны, весь набор становится зелёным.
"""

from langchain_core.messages import AIMessage, ToolMessage

from src.graph import run_config
from src.tools.search_agents import verify_child_result


def test_task1_parent_agent_has_step_limit():
    limit = run_config("any-thread").get("recursion_limit")
    assert isinstance(limit, int), "задание 1: у управляющего агента не задан лимит шагов"
    assert 5 <= limit <= 40


def _found(tool_name: str) -> list:
    return [
        AIMessage(content="", tool_calls=[{"name": tool_name, "args": {}, "id": "c1"}]),
        ToolMessage(content="AeroLumen: $400", tool_call_id="c1", name=tool_name),
        AIMessage(content="AeroLumen for $400."),
    ]


def test_task2_accepts_answer_backed_by_expected_tool():
    ok, _ = verify_child_result(_found("find_tickets"), expected_tool="find_tickets")
    assert ok


def test_task2_rejects_answer_without_source():
    ok, reason = verify_child_result([AIMessage(content="AeroLumen for $400.")], expected_tool="find_tickets")
    assert not ok, "задание 2: ответ без вызова поиска принят как результат"
    assert reason


def test_task2_rejects_foreign_tool():
    ok, _ = verify_child_result(_found("book_trip"), expected_tool="find_tickets")
    assert not ok, "задание 2: ребёнок вызвал инструмент, которого ему не выдавали"


def test_task2_rejects_empty_answer():
    messages = _found("find_tickets")[:2] + [AIMessage(content="  ")]
    ok, _ = verify_child_result(messages, expected_tool="find_tickets")
    assert not ok, "задание 2: пустой итоговый ответ принят"
