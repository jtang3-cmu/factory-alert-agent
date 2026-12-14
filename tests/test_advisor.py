"""T-AGT-02 to T-AGT-05: template and Ollama advisor tests."""

import json
import urllib.error
from typing import Any

import pandas as pd

from factory_agent.advisor import Advice, OllamaAdvisor, TemplateAdvisor
from factory_agent.tools import FactoryTools


def test_template_advisor_returns_schema_valid_sop_backed_advice(context) -> None:
    """T-AGT-02: template advice is schema-valid and cites retrieved SOPs."""
    config, _, incidents = context
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
    advice = TemplateAdvisor(config).advise(incident, sops)
    validated = Advice.model_validate(advice.model_dump())
    assert validated.alert_type == incident.alert_type
    assert validated.actions
    assert set(validated.sop_refs) <= {item["id"] for item in sops}
    assert validated.source == "template"


def test_ollama_unavailable_falls_back_to_template(context, monkeypatch) -> None:
    """T-AGT-03: an unavailable local model cannot interrupt advice generation."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    config.agent.use_ollama = True
    config.agent.ollama_max_retries = 0
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])

    def unavailable(request: Any, timeout: int) -> Any:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.urlopen", unavailable)
    advice, fallback = OllamaAdvisor(config, TemplateAdvisor(config)).advise(incident, sops, {})
    assert fallback is True
    assert advice.source == "template"


def test_missing_prompt_file_falls_back_without_network_call(context) -> None:
    """Advisor configuration errors cannot prevent template advice."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    config.agent.prompt_path = "missing-advisor-prompt.md"
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
    advice, fallback = OllamaAdvisor(config, TemplateAdvisor(config)).advise(incident, sops, {})
    assert fallback is True
    assert advice.source == "template"


def test_ollama_guardrails_override_type_and_remove_unknown_sop(context, monkeypatch) -> None:
    """T-AGT-04: model output cannot change alert type or cite unknown SOPs."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            malicious = {
                "message": {
                    "content": json.dumps(
                        {
                            "alert_type": (
                                "BREACH" if incident.alert_type == "PATTERN" else "PATTERN"
                            ),
                            "probable_cause": "Model suggestion",
                            "actions": ["Check the equipment"],
                            "urgency": "Review",
                            "sop_refs": ["SOP-FAKE-99"],
                            "confidence": 0.8,
                            "score": 0.0,
                        }
                    )
                }
            }
            return json.dumps(malicious).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Response())
    advice, fallback = OllamaAdvisor(config, TemplateAdvisor(config)).advise(incident, sops, {})
    assert fallback is False
    assert advice.alert_type == incident.alert_type
    assert advice.sop_refs == []


def test_ollama_invalid_json_retries_then_falls_back(context, monkeypatch) -> None:
    """T-AGT-05: invalid JSON gets the configured retry count and safe fallback."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    config.agent.use_ollama = True
    config.agent.ollama_max_retries = 1
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
    calls = 0

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return b'{"message":{"content":"not-json"}}'

    def invalid_response(request: Any, timeout: int) -> Response:
        nonlocal calls
        calls += 1
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", invalid_response)
    advice, fallback = OllamaAdvisor(config, TemplateAdvisor(config)).advise(incident, sops, {})
    assert calls == config.agent.ollama_max_retries + 1
    assert fallback is True
    assert advice.source == "template"


def test_ollama_non_object_json_falls_back_without_crashing(context, monkeypatch) -> None:
    """T-AGT-05: a JSON array or string reply is retried and falls back, never raises."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    config.agent.ollama_max_retries = 1
    incident = incidents[0]
    sops = FactoryTools(pd.DataFrame(), config).search_sop(incident.fault_hint, [])
    replies = iter(['["not", "an", "object"]', '"just a string"'])

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"message": {"content": next(replies)}}).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Response())
    advisor = OllamaAdvisor(config, TemplateAdvisor(config))
    advice, fallback = advisor.advise(incident, sops, {})
    assert fallback is True
    assert advice.source == "template"
    assert advisor.last_metadata["attempts"] == 2
    assert advisor.last_metadata["json_valid"] is False


def test_ollama_retry_success_is_not_counted_as_first_attempt_valid(context, monkeypatch) -> None:
    """Prompt metrics separate first-attempt JSON validity from success after retry."""
    config, _, incidents = context
    config = config.model_copy(deep=True)
    config.agent.ollama_max_retries = 1
    incident = incidents[0]
    sops = FactoryTools(pd.DataFrame(), config).search_sop(incident.fault_hint, [])
    good = json.dumps(
        {
            "probable_cause": "cause",
            "actions": ["inspect"],
            "urgency": "Review",
            "sop_refs": [sops[0]["id"], "SOP-FAKE-99"],
            "confidence": 0.5,
        }
    )
    replies = iter(["not-json", good])

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"message": {"content": next(replies)}}).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Response())
    advisor = OllamaAdvisor(config, TemplateAdvisor(config))
    advice, fallback = advisor.advise(incident, sops, {})
    assert fallback is False
    assert advisor.last_metadata["json_valid"] is True
    assert advisor.last_metadata["first_attempt_json_valid"] is False
    assert advisor.last_metadata["attempts"] == 2
    assert advisor.last_metadata["sop_refs_generated"] == 2
    assert advisor.last_metadata["sop_refs_valid"] == 1
    assert advice.sop_refs == [sops[0]["id"]]
