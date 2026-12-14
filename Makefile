.PHONY: setup data detect evaluate stream demo prompts test report all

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

demo: data
	python -m factory_agent.cli stream

prompts:
	python scripts/compare_prompts.py

report:
	python -m factory_agent.cli report

test:
	python scripts/run_tests.py

all: test data detect evaluate stream report
