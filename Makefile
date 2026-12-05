.PHONY: test lint check
test:
	uv run --no-project --with pytest -- env PYTHONPATH=src python -m pytest -q
lint:
	uvx ruff check src tests
check: lint test
