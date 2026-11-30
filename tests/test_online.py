"""Проверка на настоящем GigaChat. Нужен .env с ключом Cloud.ru.

Запуск: make test-online
"""

import uuid

import pytest
from langchain_core.messages import ToolMessage

from src.graph import build_graph, run_config

pytestmark = pytest.mark.online


async def test_live_model_loads_skill_for_trip_request():
    graph = build_graph()
    result = await graph.ainvoke(
        {"messages": [{"role": "user", "content": "Хочу к тёплому морю недорого, куда посоветуете?"}]},
        config=run_config(str(uuid.uuid4())),
    )
    tool_messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert tool_messages, "модель не предложила ни одного инструмента"
    assert all(m.tool_call_id for m in tool_messages)


async def test_live_model_answers_small_talk_without_tools():
    graph = build_graph()
    result = await graph.ainvoke(
        {"messages": [{"role": "user", "content": "Привет, просто проверяю связь."}]},
        config=run_config(str(uuid.uuid4())),
    )
    assert [m for m in result["messages"] if isinstance(m, ToolMessage)] == []
