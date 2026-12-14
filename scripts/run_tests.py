"""Run pytest with coverage and save a machine-readable summary."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
OUTPUTS.mkdir(parents=True, exist_ok=True)
coverage_path = OUTPUTS / "coverage.json"
junit_path = OUTPUTS / "junit.xml"
command = [
    sys.executable,
    "-m",
    "pytest",
    "--cov=factory_agent",
    f"--cov-report=json:{coverage_path}",
    "--cov-report=term-missing",
    f"--junitxml={junit_path}",
]
result = subprocess.run(command, cwd=ROOT, check=False)
suite_root = ET.parse(junit_path).getroot() if junit_path.exists() else ET.Element("testsuite")
suites = [suite_root] if suite_root.tag == "testsuite" else list(suite_root.findall(".//testsuite"))
coverage = json.loads(coverage_path.read_text(encoding="utf-8")) if coverage_path.exists() else {}
summary = {
    "exit_code": result.returncode,
    "tests": sum(int(suite.attrib.get("tests", 0)) for suite in suites),
    "failures": sum(int(suite.attrib.get("failures", 0)) for suite in suites),
    "errors": sum(int(suite.attrib.get("errors", 0)) for suite in suites),
    "skipped": sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
    "coverage_percent": coverage.get("totals", {}).get("percent_covered"),
}
(OUTPUTS / "test_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
sys.exit(result.returncode)
