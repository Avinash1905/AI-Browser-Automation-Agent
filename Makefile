PYTHON ?= python3
VENV ?= .venv
SRC := src/aiba
TESTS := tests

.PHONY: help install test lint format typecheck check clean build

help:
	@echo "Available targets:"
	@echo "  install     Install package in editable mode with dev extras"
	@echo "  test        Run pytest suite"
	@echo "  lint        Run ruff linter"
	@echo "  format      Format code with ruff"
	@echo "  typecheck   Run mypy strict type checks"
	@echo "  check       Run lint, typecheck, and test"
	@echo "  build       Build sdist and wheel distributions"
	@echo "  clean       Remove build, cache, and coverage artifacts"

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest $(TESTS)

lint:
	$(PYTHON) -m ruff check $(SRC) $(TESTS)

format:
	$(PYTHON) -m ruff format $(SRC) $(TESTS)

typecheck:
	$(PYTHON) -m mypy $(SRC)

check: lint typecheck test

build:
	$(PYTHON) -m build

clean:
	rm -rf build dist src/*.egg-info .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	find . -type d -name "__pycache__" -exec rm -rf {} +
