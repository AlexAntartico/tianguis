.PHONY: lint unit integration regression test

lint:
	ruff check .
	ruff format --check .
	mypy src tests

unit:
	pytest -m unit

integration:
	pytest -m integration

regression:
	pytest -m regression

test: unit integration regression
