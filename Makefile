format:
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff format --check .
	uv run ruff check .
	uv run ty check

test:
	uv run pytest

# Calls the live API: needs credentials in the environment (GRADIUM_API_KEY,
# GRADIUM_ACCESS_TOKEN or GRADIUM_PROVIDER_UID) and spends a few credits.
integration:
	uv run pytest -m integration

package:
	rm -rf dist
	uv build
	scripts/smoke_test_packages.sh dist

doc:
	uv run --group docs sphinx-build -b html docs docs/_build/html

.PHONY: format lint test integration package doc
