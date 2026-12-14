.PHONY: setup data detect evaluate stream prompts test all

setup:
	python -m pip install -r requirements.txt -e .

data:
	python scripts/generate_data.py

detect:
	python -m factory_agent.cli detect

evaluate:
	python -m factory_agent.cli evaluate

stream:
	python -m factory_agent.cli stream

prompts:
	python scripts/compare_prompts.py

test:
	python scripts/run_tests.py

all: test data evaluate detect
