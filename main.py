import asyncio
import json
import os
import uuid

from dotenv import load_dotenv
from langgraph.errors import GraphRecursionError

load_dotenv()


def _langfuse_callbacks() -> list:
    """Langfuse подключается только при заданных ключах, без них агент работает так же."""
    if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        return []
    from langfuse.langchain import CallbackHandler

    return [CallbackHandler()]


def main():
    from src.graph import build_graph, run_config
    from src.observability import tracer

    graph = build_graph()
    config = run_config(str(uuid.uuid4()), callbacks=_langfuse_callbacks())
    # Один цикл событий на весь диалог: HTTP-клиент модели держит соединения, привязанные к циклу.
    loop = asyncio.new_event_loop()

    print("Trip agent. Введите запрос, для выхода наберите exit.")
    while True:
        try:
            user_input = input("Вы: ")
        except UnicodeDecodeError:
            print("Терминал прислал некорректный UTF-8, повторите ввод.")
            continue
        if user_input.strip().lower() in {"exit", "quit"}:
            break

        try:
            result = loop.run_until_complete(
                graph.ainvoke({"messages": [{"role": "user", "content": user_input}]}, config=config)
            )
        except GraphRecursionError:
            tracer.emit("run.stopped", reason="step_limit")
            print("Агент остановлен: исчерпан лимит шагов. Уточните запрос и попробуйте ещё раз.")
            continue

        print(f"\nАгент: {result['messages'][-1].content}")
        print(f"Метрики: {json.dumps(tracer.summary(), ensure_ascii=False)}\n")


if __name__ == "__main__":
    main()
