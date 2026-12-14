"""Tests for project configuration validation."""

import pytest
from pydantic import ValidationError

from factory_agent.config import Config, load_config


def test_cfg_01_default_config_loads() -> None:
    """T-CFG-01: valid project configuration loads successfully."""
    config = load_config("config.yaml")
    assert config.data.baseline_rows < config.data.n_rows


def test_cfg_01_rejects_missing_fields_and_invalid_ranges() -> None:
    """T-CFG-01: missing fields and invalid ranges report validation errors."""
    with pytest.raises(ValidationError):
        Config.model_validate({})
    raw = load_config("config.yaml").model_dump()
    raw["data"]["baseline_rows"] = raw["data"]["n_rows"]
    with pytest.raises(ValidationError, match="baseline_rows"):
        Config.model_validate(raw)
    raw = load_config("config.yaml").model_dump()
    raw["normal_range"]["temp"] = (51.0, 45.0)
    with pytest.raises(ValidationError, match="normal_range.temp"):
        Config.model_validate(raw)
    raw = load_config("config.yaml").model_dump()
    raw["data"]["n_rows"] = "not-a-number"
    with pytest.raises(ValidationError, match="n_rows"):
        Config.model_validate(raw)
    raw = load_config("config.yaml").model_dump()
    raw["fault_groups"]["threshold_blind"].remove("variance_burst")
    with pytest.raises(ValidationError, match="fault_groups"):
        Config.model_validate(raw)
