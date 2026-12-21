format:
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff format --check .
	uv run ruff check .
	uv run ty check

test:
	uv run pytest

# Calls the live API: needs GRADIUM_API_KEY and spends a few credits.
integration:
	uv run pytest -m integration

package:
	rm -rf dist
	uv run python scripts/check_versions.py
	uv build --all-packages
	scripts/smoke_test_packages.sh dist

doc:
	uv run --group docs sphinx-build -b html docs docs/_build/html

.PHONY: format lint test integration package doc
