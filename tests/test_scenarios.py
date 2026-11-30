"""Пять обязательных сценариев демонстрации. Запускаются без сети и без ключей."""

import uuid

from langchain_core.messages import ToolMessage

from src import providers
from src.graph import build_graph, run_config
from src.middleware import BookingReadinessMiddleware, SkillScopedToolsMiddleware
from src.observability import redact, tracer
from src.providers import (
    ErrorFlightProvider,
    MockBookingProvider,
    MockFlightProvider,
    MockHotelProvider,
    SingleErrorHotelProvider,
)
from src.queue import BookingQueue, BookingTask
from src.tools import book_trip, load_destination_advisor_skill, load_trip_booking_skill, search_flights
from src.tools import search_agents
from src.tools.providers import find_hotel, find_tickets
from tests.fakes import ScriptedChatModel, call, say


def _use_child_models(monkeypatch, flights: list | None = None, hotels: list | None = None) -> None:
    """Подменяет модели дочерних агентов сценарными дублями."""
    if flights is not None:
        flights_child = search_agents._build_child(
            find_tickets, "flight", "hotel", model=ScriptedChatModel(script=flights)
        )
        monkeypatch.setattr(search_agents, "flights_agent", lambda: flights_child)
    if hotels is not None:
        hotels_child = search_agents._build_child(
            find_hotel, "hotel", "flight", model=ScriptedChatModel(script=hotels)
        )
        monkeypatch.setattr(search_agents, "hotels_agent", lambda: hotels_child)


_FLIGHT_CALL = dict(destination="Lisbon", depart_date="2026-10-03", return_date="2026-10-10", party_size=2)
_HOTEL_CALL = dict(destination="Lisbon", check_in="2026-10-03", check_out="2026-10-10", party_size=2)


# Сценарий 1. Успешный длинный маршрут: навык, зависимые чтения через дочерних агентов,
# подтверждение человеком, бронирование через очередь.


async def test_happy_long_route(monkeypatch):
    providers.flight_provider = MockFlightProvider()
    providers.hotel_provider = MockHotelProvider()
    providers.booking_provider = MockBookingProvider()
    monkeypatch.setattr("builtins.input", lambda _: "y")
    _use_child_models(
        monkeypatch,
        flights=[call("find_tickets", **_FLIGHT_CALL), say("Found three flights.")],
        hotels=[call("find_hotel", **_HOTEL_CALL), say("Found two hotels.")],
    )

    parent = ScriptedChatModel(
        script=[
            call("load_destination_advisor_skill"),
            say("How about Lisbon? Mild weather and easy on the budget."),
            call("confirm_destination", destination="Lisbon"),
            say("Lisbon it is."),
            call("load_trip_booking_skill"),
            call("search_flights", request="Lisbon, Oct 3-10, 2 travelers"),
            call("search_hotels", request="Lisbon, Oct 3-10, 2 travelers"),
            say("Here are the options."),
            call("confirm_flight", flight="AeroLumen"),
            call("confirm_hotel", hotel="Harbor View Inn"),
            call("book_trip", dates="Oct 3-10"),
            say("Booked."),
        ]
    )
    graph = build_graph(model=parent)
    config = run_config(str(uuid.uuid4()))

    async def send(text: str) -> dict:
        return await graph.ainvoke({"messages": [{"role": "user", "content": text}]}, config=config)

    await send("I like warm beaches on a budget")
    state = await send("Let's go with Lisbon")
    assert state["destination"] == "Lisbon"

    await send("Dates Oct 3 to Oct 10, 2 travelers. Show me flights and hotels.")
    state = await send("Cheapest flight and cheapest hotel, book it.")

    assert state["flight"] == "AeroLumen"
    assert state["hotel"] == "Harbor View Inn"
    tool_messages = [m for m in state["messages"] if isinstance(m, ToolMessage)]
    assert {"search_flights", "search_hotels", "book_trip"} <= {m.name for m in tool_messages}
    assert "Confirmation: TRIP-" in tool_messages[-1].content
    # tool_call_id из предложения модели сохраняется в ответном ToolMessage
    assert all(m.tool_call_id.startswith("call_") for m in tool_messages)
    assert tracer.metrics.child_agent_calls == 2
    assert tracer.metrics.tool_calls == 8


# Сценарий 2. Короткий маршрут: запрос не про поездки обходится одним обращением
# к модели и без инструментов. Разница с первым сценарием видна в метриках.


async def test_cheap_route_skips_tools_entirely():
    graph = build_graph(model=ScriptedChatModel(script=[say("Hi! I can help you plan a trip.")]))
    result = await graph.ainvoke(
        {"messages": [{"role": "user", "content": "Hi, just testing you out."}]},
        config=run_config(str(uuid.uuid4())),
    )

    assert [m for m in result["messages"] if isinstance(m, ToolMessage)] == []
    assert tracer.summary() == {"model_calls": 1, "tool_calls": 0, "tool_errors": 0, "child_agent_calls": 0}


# Сценарий 3. Отклонённое предложение: эффект без подтверждения, недопустимый
# переход и неполное состояние блокируются до исполнения, причина понятна.


async def test_book_trip_rejects_when_state_incomplete():
    result = await book_trip.coroutine(dates="Oct 3-10", tool_call_id="tc1", destination=None, flight=None, hotel=None)
    assert result.status == "error"
    assert "missing confirmed" in result.content


async def test_book_trip_blocked_without_human_confirmation(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "n")
    result = await book_trip.coroutine(
        dates="Oct 3-10", tool_call_id="tc1", destination="Lisbon", flight="AeroLumen $400", hotel="Harbor View Inn"
    )
    assert "canceled" in result.content.lower()


async def test_invalid_transition_hides_tools_structurally():
    class _FakeRequest:
        def __init__(self, state, tools):
            self.state = state
            self.tools = tools

        def override(self, tools):
            self.tools = tools
            return self

    async def handler(request):
        return request

    request = _FakeRequest(
        state={},
        tools=[load_destination_advisor_skill, load_trip_booking_skill, search_flights, book_trip],
    )
    result = await SkillScopedToolsMiddleware().awrap_model_call(request, handler)
    assert {t.name for t in result.tools} == {"load_destination_advisor_skill"}

    request = _FakeRequest(state={"flight": None, "hotel": None}, tools=[book_trip])
    result = await BookingReadinessMiddleware().awrap_model_call(request, handler)
    assert result.tools == []


async def test_search_is_rejected_before_destination_is_confirmed():
    result = await search_flights.coroutine(request="Flights to Lisbon", tool_call_id="tc1", destination=None)
    assert result.status == "error"
    assert "confirm_destination" in result.content


# Сценарий 4. Временная ошибка: чтение повторяется в пределах лимита, успешный
# результат берётся из кэша, при исчерпании попыток агент деградирует без падения.


async def test_transient_read_failure_then_success_and_cache(monkeypatch):
    providers.hotel_provider = SingleErrorHotelProvider()
    _use_child_models(
        monkeypatch,
        hotels=[
            call("find_hotel", **_HOTEL_CALL),
            say("Two hotels found."),
            call("find_hotel", **_HOTEL_CALL),
            say("Two hotels found."),
        ],
    )

    first = await search_agents.search_hotels.coroutine(request="Hotels in Lisbon", tool_call_id="tc1", destination="Lisbon")
    assert first.status == "success"
    assert len(providers.hotel_provider._cache) == 1

    second = await search_agents.search_hotels.coroutine(request="Hotels in Lisbon", tool_call_id="tc2", destination="Lisbon")
    assert second.status == "success"
    assert len(providers.hotel_provider._cache) == 1


async def test_permanent_read_failure_degrades_gracefully(monkeypatch):
    providers.flight_provider = ErrorFlightProvider()
    _use_child_models(
        monkeypatch,
        flights=[call("find_tickets", **_FLIGHT_CALL), say("Flight search is unavailable right now.")],
    )

    result = await search_flights.coroutine(request="Flights to Lisbon", tool_call_id="tc1", destination="Lisbon")
    assert result.status == "error"
    assert "unavailable" in result.content


# Сценарий 5. Повторная доставка после сбоя и исчерпание попыток.


async def test_redelivery_after_crash_does_not_repeat_business_op():
    queue = BookingQueue()
    calls = []

    class CountingBookingProvider:
        async def reserve(self, destination, dates, flight, hotel):
            calls.append((destination, dates, flight, hotel))
            return "TRIP-FIXED"

    providers.booking_provider = CountingBookingProvider()

    key = "Lisbon|AeroLumen|Harbor View Inn"
    trip = dict(destination="Lisbon", dates="Oct 3-10", flight="AeroLumen", hotel="Harbor View Inn")
    task = BookingTask(message_id="m1", idempotency_key=key, **trip)

    confirmation = await queue._reserve(task)
    queue._save_result(task, confirmation)
    # Здесь процесс падает: результат сохранён, ack не отправлен.

    assert not queue.is_acked(key)
    assert len(calls) == 1

    queue.publish(BookingTask(message_id="m2-redelivered", idempotency_key=key, **trip))
    await queue.run_worker_once()

    assert queue.is_acked(key)
    assert queue.result_for(key) == "TRIP-FIXED"
    assert len(calls) == 1


async def test_same_message_is_not_published_twice():
    queue = BookingQueue()
    task = BookingTask(message_id="m1", idempotency_key="k", destination="Lisbon", dates="d", flight="f", hotel="h")
    assert queue.publish(task) is True
    assert queue.publish(task) is False


async def test_priority_order_and_retry_exhaustion_moves_task_to_dlq():
    queue = BookingQueue()

    class AlwaysFailingProvider:
        async def reserve(self, *_args, **_kwargs):
            raise TimeoutError("provider down")

    providers.booking_provider = AlwaysFailingProvider()

    trip = dict(destination="Prague", dates="Nov 1-5", flight="BlueArc", hotel="Meridian Suites")
    queue.publish(BookingTask(message_id="low", idempotency_key="low", priority=5, max_attempts=1, **trip))
    queue.publish(BookingTask(message_id="high", idempotency_key="high", priority=0, max_attempts=1, **trip))

    await queue.run_worker_once()
    assert [t.message_id for t in queue.dlq] == ["high"]

    await queue.run_worker_once()
    assert queue.dlq_reason("low") is not None
    assert queue.result_for("low") is None


def test_trace_does_not_leak_secrets():
    tracer.emit("config.loaded", settings={"GIGACHAT_CREDENTIALS": "abc", "scope": "B2B"}, api_key="abc")
    event = tracer.events[-1]
    assert event["settings"] == {"GIGACHAT_CREDENTIALS": "[REDACTED]", "scope": "B2B"}
    assert event["api_key"] == "[REDACTED]"
    assert redact(["ok", {"password": "x"}]) == ["ok", {"password": "[REDACTED]"}]
