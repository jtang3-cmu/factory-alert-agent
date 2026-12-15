"""Shared fixtures for agent and advisor tests."""

from typing import Any

import pandas as pd
import pytest

from factory_agent.config import Config, load_config
from factory_agent.detector import (
    FEATURE_COLUMNS,
    fit_iforest,
    fuse,
    iforest_scores,
    threshold_check,
)
from factory_agent.generator import generate_sensor_data
from factory_agent.incidents import build_incidents
from factory_agent.preprocess import preprocess_sensor_data


@pytest.fixture(scope="session")
def context() -> tuple[Config, pd.DataFrame, list[Any]]:
    """Create a deterministic data set and batch incidents for agent checks."""
    config = load_config("config.yaml")
    config.agent.use_ollama = False
    raw = generate_sensor_data(config)
    processed, _ = preprocess_sensor_data(raw, config)
    baseline_mask = (processed.index < config.data.baseline_rows) & ~processed["unscorable"]
    model = fit_iforest(processed.loc[baseline_mask, list(FEATURE_COLUMNS)], config)
    rule = threshold_check(processed, config)
    scores = iforest_scores(model, processed)
    fused_scores = fuse(rule, scores, config)
    scored = rule.join(fused_scores.drop(columns="if_score"))
    return config, processed, build_incidents(processed, scored, config)
