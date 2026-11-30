import os

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

# GigaChat доступен через Cloud.ru Foundation Models с OpenAI-совместимым API.
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://foundation-models.api.cloud.ru/v1")
CLOUDRU_API_KEY = SecretStr(os.environ.get("CLOUDRU_API_KEY", ""))


class CloudRuChatOpenAI(ChatOpenAI):
    """ChatOpenAI для Cloud.ru.

    Cloud.ru отклоняет запрос, если в истории есть вызов инструмента, которого нет
    в текущем списке tools. Middleware прячет инструменты после смены навыка,
    поэтому такие вызовы и их результаты в запрос не попадают. В состоянии графа
    история остаётся полной.
    """

    def _get_request_payload(self, input_, *, stop=None, **kwargs) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        declared = {tool["function"]["name"] for tool in payload.get("tools", [])}
        hidden_call_ids = set()
        messages = []
        for message in payload["messages"]:
            if message.get("role") == "tool" and message.get("tool_call_id") in hidden_call_ids:
                continue
            calls = message.get("tool_calls")
            if calls:
                kept = [call for call in calls if call["function"]["name"] in declared]
                hidden_call_ids |= {call["id"] for call in calls if call not in kept}
                if not kept and not message.get("content"):
                    continue
                if kept:
                    message = {**message, "tool_calls": kept}
                else:
                    message = {key: value for key, value in message.items() if key != "tool_calls"}
            messages.append(message)
        payload["messages"] = messages
        return payload


def get_agent_llm() -> ChatOpenAI:
    """Модель управляющего агента."""
    return CloudRuChatOpenAI(
        model=os.environ.get("AGENT_MODEL", "GigaChat/GigaChat-3-Pro"),
        temperature=0.0,
        base_url=LLM_BASE_URL,
        api_key=CLOUDRU_API_KEY,
    )


def get_cheap_llm() -> ChatOpenAI:
    """Модель дочерних агентов. Им хватает модели попроще, имя задаётся в .env."""
    return CloudRuChatOpenAI(
        model=os.environ.get("CHILD_MODEL", "GigaChat/GigaChat-3-Pro"),
        temperature=0.0,
        base_url=LLM_BASE_URL,
        api_key=CLOUDRU_API_KEY,
    )
