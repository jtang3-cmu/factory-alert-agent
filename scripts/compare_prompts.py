"""Run the live advisor prompt comparison against a local Ollama server."""

import json
import sys
import urllib.request
from pathlib import Path

from factory_agent.config import load_config
from factory_agent.evaluate import evaluate_prompt_versions


def main(config_path: str = "config.yaml") -> int:
    """Warm up the local model, compare prompt versions, and save the results."""
    cfg = load_config(config_path)
    agent = cfg.agent.model_copy(update={"use_ollama": True})
    cfg = cfg.model_copy(update={"agent": agent})
    warmup = json.dumps({"model": agent.ollama_model, "stream": False, "messages": []}).encode(
        "utf-8"
    )
    request = urllib.request.Request(
        f"{agent.ollama_url.rstrip('/')}/api/chat",
        data=warmup,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=agent.ollama_timeout_s * 5) as response:
            response.read()
    except OSError as error:
        print(f"Ollama is not reachable at {agent.ollama_url}: {error}", file=sys.stderr)
        return 1
    result = evaluate_prompt_versions(cfg)
    result["model"] = agent.ollama_model
    output = Path(cfg.paths.outputs) / "prompt_comparison.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    for name, metrics in result["versions"].items():
        print(
            f"{name}: json={metrics['json_valid_rate']:.2f} "
            f"first_try={metrics['first_attempt_json_valid_rate']:.2f} "
            f"schema={metrics['schema_valid_rate']:.2f} "
            f"sop_acc={metrics['sop_reference_accuracy']}"
        )
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
