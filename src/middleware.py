import os
from collections.abc import Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.observability import tracer

_ALWAYS_AVAILABLE = {"load_destination_advisor_skill"}

_SKILL_TOOLS = {
    "destination-advisor": {"confirm_destination"},
    "trip-booking": {"search_flights", "search_hotels", "confirm_flight", "confirm_hotel", "book_trip"},
}


class SkillScopedToolsMiddleware(AgentMiddleware):
    """Показывает модели инструменты навыка только после загрузки этого навыка.

    Навык бронирования открывается после подтверждения направления. Лишние
    инструменты убираются из схемы до вызова модели, так что предложить их она
    не может.
    """

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        state = request.state
        allowed = set(_ALWAYS_AVAILABLE) | _SKILL_TOOLS.get(state.get("active_skill"), set())
        if state.get("destination"):
            allowed.add("load_trip_booking_skill")

        request = request.override(tools=[t for t in request.tools if getattr(t, "name", None) in allowed])
        return await handler(request)


class BookingReadinessMiddleware(AgentMiddleware):
    """Прячет book_trip, пока рейс и отель не подтверждены."""

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        state = request.state
        if not (state.get("flight") and state.get("hotel")):
            request = request.override(tools=[t for t in request.tools if getattr(t, "name", None) != "book_trip"])
        return await handler(request)


class RunMetricsMiddleware(AgentMiddleware):
    """Считает обращения к модели и вызовы инструментов в момент исполнения.

    Считать по списку сообщений после запуска ненадёжно: отклонённые вызовы и
    повторы там выглядят одинаково. Если заданы ключи Langfuse, те же числа
    уходят и туда.
    """

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        tracer.metrics.model_calls += 1
        tracer.emit("model.call", tools=sorted(getattr(t, "name", "?") for t in request.tools))
        return await handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command]],
    ) -> ToolMessage | Command:
        tool_name = request.tool_call.get("name")
        result = await handler(request)

        message = result.update["messages"][0] if isinstance(result, Command) else result
        success = not (isinstance(message, ToolMessage) and message.status == "error")

        tracer.metrics.tool_calls += 1
        if not success:
            tracer.metrics.tool_errors += 1
        tracer.emit("tool.call", tool=tool_name, tool_call_id=request.tool_call.get("id"), success=success)

        if os.environ.get("LANGFUSE_PUBLIC_KEY"):
            from langfuse import get_client

            client = get_client()
            client.score_current_trace(name="tool_call_count", value=1, data_type="NUMERIC", comment=tool_name)
            client.score_current_trace(
                name="tool_success", value=1.0 if success else 0.0, data_type="NUMERIC", comment=tool_name
            )
        return result
