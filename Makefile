.PHONY: setup data detect evaluate stream test all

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

test:
	python scripts/run_tests.py

all: test data evaluate detect
