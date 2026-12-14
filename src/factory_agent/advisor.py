"""Template and optional local Ollama advice generation."""

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from factory_agent.config import Config
from factory_agent.incidents import Incident


class Advice(BaseModel):
    """Validated incident advice constrained to detector-owned alert types."""

    model_config = ConfigDict(extra="ignore")

    alert_type: Literal["BREACH", "PATTERN"]
    probable_cause: str
    actions: list[str] = Field(min_length=1, max_length=5)
    urgency: str
    sop_refs: list[str]
    confidence: float = Field(ge=0, le=1)
    source: Literal["ollama", "template"]


class TemplateAdvisor:
    """Build offline advice from approved SOP entries."""

    def __init__(self, config: Config) -> None:
        """Store configuration for deterministic advice construction."""
        self.config = config

    def advise(self, incident: Incident, sops: list[dict[str, Any]]) -> Advice:
        """Construct advice using SOP content and incident evidence."""
        selected = sops or []
        actions = [str(action) for sop in selected for action in sop["actions"]][:5]
        if not actions:
            actions = ["Verify the sensor reading against an independent reference"]
        hint = incident.fault_hint
        base = (
            self.config.agent.confidence_unknown_base
            if hint == "unknown"
            else self.config.agent.confidence_known_base
        )
        confidence = min(1.0, base + self.config.agent.confidence_per_row * incident.n_rows)
        title = selected[0]["title"] if selected else "an unknown equipment condition"
        checks = "; ".join(selected[0]["checks"][:2]) if selected else "verify sensor readings"
        return Advice(
            alert_type=cast(Literal["BREACH", "PATTERN"], incident.alert_type),
            probable_cause=(
                f"The observed pattern is consistent with {title}. Suggested checks: {checks}."
            ),
            actions=actions,
            urgency=str(selected[0]["urgency"]) if selected else "Routine review",
            sop_refs=[str(sop["id"]) for sop in selected[:2]],
            confidence=confidence,
            source="template",
        )


class OllamaAdvisor:
    """Request JSON advice from a local Ollama server with safe fallback."""

    def __init__(self, config: Config, template: TemplateAdvisor) -> None:
        """Store connection settings and the mandatory fallback advisor."""
        self.config = config
        self.template = template
        self.last_metadata: dict[str, Any] = {}

    def advise(
        self, incident: Incident, sops: list[dict[str, Any]], context: dict[str, Any]
    ) -> tuple[Advice, bool]:
        """Return validated model advice or template advice plus fallback status."""
        valid_refs = {str(sop["id"]) for sop in sops}
        self.last_metadata = {
            "json_valid": False,
            "first_attempt_json_valid": False,
            "schema_valid": False,
            "attempts": 0,
            "sop_refs_generated": 0,
            "sop_refs_valid": 0,
        }
        try:
            system_prompt = Path(self.config.agent.prompt_path).read_text(encoding="utf-8")
        except OSError:
            return self.template.advise(incident, sops), True
        payload = {
            "model": self.config.agent.ollama_model,
            "stream": False,
            "format": "json",
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"incident": incident.to_dict(), "context": context, "sops": sops},
                        default=str,
                    ),
                },
            ],
        }
        request = urllib.request.Request(
            f"{self.config.agent.ollama_url.rstrip('/')}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(self.config.agent.ollama_max_retries + 1):
            self.last_metadata["attempts"] = attempt + 1
            try:
                with urllib.request.urlopen(
                    request, timeout=self.config.agent.ollama_timeout_s
                ) as response:
                    response_data = json.loads(response.read().decode("utf-8"))
                raw_content = response_data["message"]["content"]
                parsed = json.loads(raw_content)
                if not isinstance(parsed, dict):
                    continue
                self.last_metadata["json_valid"] = True
                if attempt == 0:
                    self.last_metadata["first_attempt_json_valid"] = True
                raw_value = parsed.get("sop_refs", [])
                raw_refs = [str(ref) for ref in raw_value] if isinstance(raw_value, list) else []
                self.last_metadata["sop_refs_generated"] = len(raw_refs)
                self.last_metadata["sop_refs_valid"] = sum(ref in valid_refs for ref in raw_refs)
                parsed["alert_type"] = incident.alert_type
                parsed["source"] = "ollama"
                parsed["sop_refs"] = [ref for ref in raw_refs if ref in valid_refs]
                if not parsed.get("actions"):
                    continue
                advice = Advice.model_validate(parsed)
                self.last_metadata["schema_valid"] = True
                return advice, False
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                urllib.error.URLError,
            ):
                continue
        return self.template.advise(incident, sops), True


def build_advisor(config: Config) -> TemplateAdvisor | OllamaAdvisor:
    """Create the configured advisor with a guaranteed template fallback."""
    template = TemplateAdvisor(config)
    if config.agent.use_ollama:
        return OllamaAdvisor(config, template)
    return template
