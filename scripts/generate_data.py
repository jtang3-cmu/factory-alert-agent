"""Generate sensor data and its quality report."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from factory_agent.config import load_config  # noqa: E402
from factory_agent.generator import generate_sensor_data  # noqa: E402
from factory_agent.preprocess import preprocess_sensor_data  # noqa: E402

config = load_config(ROOT / "config.yaml")
data_path = ROOT / config.data.csv_path
quality_path = ROOT / config.paths.outputs / "data_quality.json"
frame = generate_sensor_data(config, data_path)
_, quality = preprocess_sensor_data(frame, config, quality_path)
print(f"Generated {len(frame)} rows in {data_path}")
print(f"Wrote data quality summary to {quality_path}: {quality['unscorable_rows']} unscorable rows")
