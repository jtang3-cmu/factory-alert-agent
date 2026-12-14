"""Causal threshold and Isolation Forest anomaly scoring."""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from factory_agent.config import Config, SensorName

LOGGER = logging.getLogger(__name__)
SENSORS: tuple[SensorName, ...] = ("temp", "pressure", "vibration")
FEATURE_COLUMNS: tuple[str, ...] = tuple(
    f"{prefix}_{sensor}" for prefix in ("z", "rstd", "delta") for sensor in SENSORS
)


@dataclass
class IForestModel:
    """Persistable Isolation Forest, baseline scaler, and score calibration."""

    scaler: StandardScaler
    estimator: IsolationForest
    q50: float
    q99: float
    feature_columns: tuple[str, ...]


def threshold_check(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Score strict breaches using only the problem's supplied thresholds."""
    result = pd.DataFrame(index=df.index)
    for sensor in SENSORS:
        source_column = f"{sensor}_clean" if f"{sensor}_clean" in df.columns else sensor
        values = pd.to_numeric(df[source_column], errors="coerce")
        if sensor == "vibration":
            breach = values.gt(cfg.abnormal_threshold["vibration_high"])
        else:
            breach = values.gt(cfg.abnormal_threshold[f"{sensor}_high"]) | values.lt(
                cfg.abnormal_threshold[f"{sensor}_low"]
            )
        result[f"breach_{sensor}"] = breach.fillna(False).astype(bool)
    result["hard_breach"] = result[[f"breach_{sensor}" for sensor in SENSORS]].any(axis=1)
    result["rule_score"] = result["hard_breach"].astype(float)
    if "unscorable" in df.columns:
        result["unscorable"] = df["unscorable"].astype(bool)
    else:
        result["unscorable"] = False
    return result


def _feature_frame(features: pd.DataFrame) -> pd.DataFrame:
    """Select the ordered nine-dimensional detector feature matrix."""
    missing = set(FEATURE_COLUMNS).difference(features.columns)
    if missing:
        raise ValueError(f"missing detector features: {sorted(missing)}")
    return features.loc[:, FEATURE_COLUMNS].astype(float)


def fit_iforest(features_baseline: pd.DataFrame, cfg: Config) -> IForestModel:
    """Fit a scaler and novelty Isolation Forest using baseline rows only."""
    baseline = _feature_frame(features_baseline)
    if "unscorable" in features_baseline.columns:
        baseline = baseline.loc[~features_baseline["unscorable"].astype(bool)]
    if baseline.empty:
        raise ValueError("baseline has no scorable feature rows")
    if not np.isfinite(baseline.to_numpy()).all():
        raise ValueError("baseline detector features must be finite")
    scaler = StandardScaler()
    baseline_scaled = scaler.fit_transform(baseline)
    estimator = IsolationForest(
        n_estimators=cfg.detector.n_estimators,
        random_state=cfg.seed,
        contamination="auto",
        n_jobs=1,
    )
    estimator.fit(baseline_scaled)
    raw_baseline = -estimator.score_samples(baseline_scaled)
    q50, q99 = np.quantile(raw_baseline, [0.50, 0.99])
    if q99 == q50:
        LOGGER.warning("baseline Isolation Forest q99 equals q50; score scale is degenerate")
    return IForestModel(
        scaler=scaler,
        estimator=estimator,
        q50=float(q50),
        q99=float(q99),
        feature_columns=FEATURE_COLUMNS,
    )


def iforest_scores(model: IForestModel, features: pd.DataFrame) -> pd.Series:
    """Return calibrated causal anomaly scores, leaving unscorable rows missing."""
    selected = _feature_frame(features)
    scorable = pd.Series(True, index=features.index)
    if "unscorable" in features.columns:
        scorable &= ~features["unscorable"].astype(bool)
    finite = pd.Series(np.isfinite(selected.to_numpy()).all(axis=1), index=features.index)
    scorable &= finite
    scores = pd.Series(np.nan, index=features.index, name="if_score", dtype=float)
    if not scorable.any():
        return scores
    raw = -model.estimator.score_samples(model.scaler.transform(selected.loc[scorable]))
    denominator = 2.0 * (model.q99 - model.q50)
    if denominator == 0:
        denominator = np.finfo(float).eps
    calibrated = np.clip((raw - model.q50) / denominator, 0.0, 1.0)
    scores.loc[scorable] = calibrated
    return scores


def fuse(rule: pd.DataFrame, iforest: pd.Series, cfg: Config) -> pd.DataFrame:
    """Fuse threshold and ML scores into binary alerts and two alert types."""
    if not rule.index.equals(iforest.index):
        raise ValueError("rule results and Isolation Forest scores must have matching indices")
    hard_breach = rule["hard_breach"].astype(bool)
    rule_score = rule["rule_score"].astype(float)
    scorable = ~rule.get("unscorable", pd.Series(False, index=rule.index)).astype(bool)
    scorable &= iforest.notna()
    if cfg.detector.fusion == "max":
        rule_component = hard_breach.astype(float) * cfg.detector.hard_breach_floor
        fused_score = pd.concat(
            [rule_component.rename("rule"), iforest.rename("iforest")], axis=1
        ).max(axis=1, skipna=True)
    else:
        weights = cfg.detector.weighted
        fused_score = weights["rule"] * rule_score + weights["iforest"] * iforest
        floor_scores = pd.Series(
            np.maximum(fused_score.to_numpy(), cfg.detector.hard_breach_floor),
            index=fused_score.index,
        )
        fused_score = fused_score.where(~hard_breach, floor_scores)
    fused_score = fused_score.where(scorable)
    is_alert = scorable & fused_score.ge(cfg.detector.alert_threshold)
    alert_types = pd.Series([None] * len(rule), index=rule.index, dtype=object, name="alert_type")
    alert_types.loc[is_alert & ~hard_breach] = "PATTERN"
    alert_types.loc[is_alert & hard_breach] = "BREACH"

    escalated = pd.Series(False, index=rule.index, dtype=bool)
    if cfg.detector.pattern_escalate_rows > 0:
        run_length = 0
        for index in rule.index:
            if bool(is_alert.loc[index]) and alert_types.loc[index] == "PATTERN":
                run_length += 1
                escalated.loc[index] = run_length > cfg.detector.pattern_escalate_rows
            else:
                run_length = 0
    return pd.DataFrame(
        {
            "if_score": iforest,
            "fused_score": fused_score,
            "is_alert": is_alert.astype(bool),
            "alert_type": alert_types,
            "escalated": escalated,
            "scored": scorable.astype(bool),
        },
        index=rule.index,
    )


def save_iforest(model: IForestModel, path: str | Path) -> None:
    """Persist the fitted scaler, estimator, and calibration parameters."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, target)


def load_iforest(path: str | Path) -> IForestModel:
    """Load a persisted Isolation Forest bundle."""
    model = joblib.load(Path(path))
    if not isinstance(model, IForestModel):
        raise ValueError("model file does not contain an IForestModel bundle")
    return cast(IForestModel, model)
