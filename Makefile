.PHONY: setup test lint sync analyze briefing demo server live hermes-setup hermes-test agent ops docker-check

setup:
	uv sync --locked --no-editable

test: setup
	.venv/bin/python -m pytest -q --cov=transitwatch --cov-fail-under=85

lint: setup
	.venv/bin/ruff check src tests demo hermes
	.venv/bin/ruff format --check src tests demo hermes
	.venv/bin/python -m mypy src

sync analyze briefing server: setup
	.venv/bin/transitwatch $@

demo: setup
	.venv/bin/python demo/run.py

live: sync
	.venv/bin/transitwatch analyze

hermes-setup: setup
	@test -x .agent/bin/python || uv venv --python 3.12 .agent
	uv pip install --python .agent/bin/python 'hermes-agent[mcp,cli]==0.19.0'

hermes-test: hermes-setup
	.venv/bin/python hermes/launch.py test
	.venv/bin/python hermes/launch.py probe

ops: hermes-setup
	.venv/bin/python hermes/launch.py ops

agent: hermes-setup
	.venv/bin/python hermes/launch.py

docker-check:
	@command -v docker >/dev/null || (echo "Docker CLI is required for docker-check"; exit 1)
	docker compose config >/dev/null
	docker build --check .
	docker compose run --rm --build demo

.PHONY: agent-check
agent-check: hermes-setup
	.venv/bin/python demo/check_agent.py
