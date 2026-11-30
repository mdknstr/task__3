install:
	uv sync

test:
	uv run pytest

test-online:
	uv run pytest -m online

run:
	uv run python main.py
