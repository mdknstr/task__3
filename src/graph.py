from langchain.agents import create_agent
from langgraph.checkpoint.memory import MemorySaver

from src.llm import get_agent_llm
from src.middleware import BookingReadinessMiddleware, RunMetricsMiddleware, SkillScopedToolsMiddleware
from src.state import TripState
from src.tools import (
    book_trip,
    confirm_destination,
    confirm_flight,
    confirm_hotel,
    load_destination_advisor_skill,
    load_trip_booking_skill,
    search_flights,
    search_hotels,
    skills_summary,
)

SYSTEM_PROMPT = f"""You are a trip-planning assistant.

You have access to specialized skills, each with detailed instructions for a
specific kind of request. Skills available:

{skills_summary()}

Look at the tools you actually have available right now, not just this
description. Call whichever load_*_skill tool is present and matches what
the traveler needs, then follow that skill's instructions for the rest of
this reply. A skill's tool only appears once its precondition is met (for
example, booking needs a destination confirmed first). If you don't see a tool
you expected, its precondition isn't met yet, so work toward it instead of
describing the situation or waiting.

If nothing you have fits the request (small talk, general questions,
anything outside trip planning), just answer directly and helpfully.

A skill's other tools only appear once you've loaded that skill. Some tools
enforce ordering and will reject a call with a reason instead of acting.
Read the rejection and follow what it asks for instead of retrying the same
call.

Act as soon as you have what a tool needs. Don't ask the traveler a separate
"should I proceed?" or "shall I confirm that?" question first. Tools named
confirm_* record a choice the traveler already stated in the conversation;
they are not a request for the traveler to confirm again. If the traveler
already told you the answer, just call the tool."""


def build_graph(model=None):
    """Собирает управляющего агента. Параметр model нужен тестам для подмены GigaChat."""
    return create_agent(
        model or get_agent_llm(),
        tools=[
            load_destination_advisor_skill,
            load_trip_booking_skill,
            confirm_destination,
            search_flights,
            search_hotels,
            confirm_flight,
            confirm_hotel,
            book_trip,
        ],
        system_prompt=SYSTEM_PROMPT,
        state_schema=TripState,
        middleware=[SkillScopedToolsMiddleware(), BookingReadinessMiddleware(), RunMetricsMiddleware()],
        checkpointer=MemorySaver(),
    )


def run_config(thread_id: str, callbacks: list | None = None) -> dict:
    """Конфигурация одного запуска графа.

    TODO, задание 1. У дочерних агентов лимит шагов задан (см. search_agents.py),
    а у управляющего агента его нет: сейчас работает умолчание LangGraph, которое
    может поменяться с версией библиотеки. Добавьте сюда recursion_limit и
    вынесите число в именованную константу.
    """

    RECURSION_LIMIT = 30

    config: dict = {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}
    if callbacks:
        config["callbacks"] = callbacks
    return config
