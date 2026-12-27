"""Research-only causal selectors fitted to conditional model costs."""
from __future__ import annotations

import numpy as np
import torch
from sklearn.tree import DecisionTreeRegressor

from parameter_features import encoder_features

MODELS = ("A0", "C4", "S3", "H2", "F4+S3", "F5+S3")
HORIZONS = (30, 60, 120)
POSITIONS = np.array([5, 11, 23])
MINUTES = np.arange(5, 121, 5)
FEATURE_NAMES = (
    "origin_range", "slope_5m", "slope_15m", "slope_30m", "acceleration_15m",
    "carbs_60m", "carbs_120m", "bolus_60m", "bolus_IOB", "basal_IOB",
    "COB_40m", "COB_80m", "disagreement_30m", "disagreement_60m",
    "disagreement_120m", "mean_path_disagreement",
)
GROUPS = {
    "M1": (0,),
    "M2": (1, 2, 3, 4),
    "M3": tuple(range(5, 12)),
    "M4": tuple(range(12, 16)),
    "M5": tuple(range(len(FEATURE_NAMES))),
    "M6": tuple(range(len(FEATURE_NAMES))),
    "M7": tuple(range(len(FEATURE_NAMES))),
}


def glucose_range(value):
    return np.where(value < 70., 0, np.where(value > 180., 2, 1))


@torch.inference_mode()
def historical_indicators(history):
    """Use only the 289 historical observations through the forecast origin."""
    if history.ndim != 3 or history.shape[1:] != (289, 4):
        raise ValueError("Expected the original 24-hour history with boundary token")
    values = np.asarray(history)
    glucose = values[:, :, 0]
    slopes = [(glucose[:, -1] - glucose[:, -lag-1]) / (5. * lag) for lag in (1, 3, 6)]
    acceleration = (glucose[:, -1] - 2.*glucose[:, -4] + glucose[:, -7]) / 225.
    extras = []
    for batch in torch.as_tensor(values, dtype=torch.float32).split(512):
        features, _ = encoder_features(batch, ("iob", "cob"))
        extras.append(features[:, -1, 4:].numpy())
    return np.column_stack((glucose_range(glucose[:, -1]), *slopes, acceleration,
                            values[:, -12:, 3].sum(axis=1), values[:, -24:, 3].sum(axis=1),
                            values[:, -12:, 2].sum(axis=1), np.concatenate(extras))).astype(np.float64)


def indicators(history_features, deployment_paths):
    """Disagreement uses the deployment paths in both evaluation modes."""
    if deployment_paths.shape != (len(history_features), len(MODELS), 24):
        raise ValueError("Unmatched candidate forecasts")
    spread = np.std(deployment_paths, axis=1)
    return np.column_stack((history_features, spread[:, POSITIONS], spread.mean(axis=1)))


def model_cost(paths, target, settings):
    """Continuous supervised costs; future values are training outcomes only.

    paths: seed, mode, window, model, time; target: window, time.
    Returns costs averaged over the forecast modes with separate horizons.
    """
    endpoint = paths[..., POSITIONS]
    actual = target[:, POSITIONS][None, None, :, None, :]
    observed = glucose_range(actual)
    predicted = glucose_range(endpoint)
    tolerance = np.where(observed == 2, 30., 22.)
    error = np.abs(endpoint - actual)
    weights = np.where(observed == 1, 1., settings["excursion_weight"])
    wrong_direction = (predicted != observed)
    false_alarm = (predicted != 1) & wrong_direction
    missed = (observed != 1) & wrong_direction
    point = weights * (error / tolerance + settings["inaccuracy_weight"] * (error >= tolerance))
    point += settings["false_alarm_weight"] * false_alarm + settings["missed_weight"] * missed
    trajectory = np.abs(paths-target[None,None,:,None,:]).mean(axis=-1) / 22.
    return point.mean(axis=1) + settings["trajectory_weight"] * trajectory.mean(axis=1)[...,None]


def tree_payload(tree):
    return {"feature": tree.tree_.feature.tolist(), "threshold": tree.tree_.threshold.tolist(),
            "left": tree.tree_.children_left.tolist(), "right": tree.tree_.children_right.tolist(),
            "cost": tree.tree_.value[:, :, 0].tolist()}


def fit_policy(name, config, features, costs, horizons_weight):
    """Fit only on supplied development-training patient rows."""
    columns = GROUPS[name]
    x = features[:, columns]
    if costs.shape != (len(x), len(MODELS), 3):
        raise ValueError("Unexpected model risk shape")
    target = costs.reshape(len(x), -1) if name == "M7" else costs @ np.asarray(horizons_weight)
    policy = {"variant": name, "config": config, "features": list(columns)}
    if name == "M1":
        global_cost = target.mean(axis=0)
        values = []
        for group in range(3):
            take = x[:, 0] == group
            support = take.sum()
            prior = config["shrinkage"]
            values.append(((target[take].sum(axis=0) + prior*global_cost)/(support+prior)).tolist())
        return {**policy, "range_costs": values}
    tree = DecisionTreeRegressor(max_depth=config["depth"], min_samples_leaf=config["min_leaf"],
                                 random_state=42)
    tree.fit(x, target)
    return {**policy, "tree": tree_payload(tree)}


def conditional_cost(policy, features):
    x = np.asarray(features, dtype=np.float32)[:, policy["features"]]
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite forecast-time indicator")
    if policy["variant"] == "M1":
        return np.asarray(policy["range_costs"])[x[:, 0].astype(int)]
    tree = policy["tree"]
    feature, threshold = np.asarray(tree["feature"]), np.asarray(tree["threshold"])
    left, right = np.asarray(tree["left"]), np.asarray(tree["right"])
    nodes = np.zeros(len(x), dtype=int)
    while (left[nodes] != -1).any():
        active = np.flatnonzero(left[nodes] != -1)
        node = nodes[active]
        nodes[active] = np.where(x[active, feature[node]] <= threshold[node], left[node], right[node])
    return np.asarray(tree["cost"])[nodes]


def soft_weights(cost, temperature):
    scaled = -(cost-cost.min(axis=-1, keepdims=True))/temperature
    weight = np.exp(scaled)
    return weight/weight.sum(axis=-1, keepdims=True)


def horizon_weights(anchors):
    """Cubic smoothstep provides continuous weights with zero seam derivative."""
    if anchors.shape[1:] != (3, len(MODELS)):
        raise ValueError("Incorrect horizon weight dimensions")
    first = np.clip((MINUTES-30.)/30., 0., 1.)
    second = np.clip((MINUTES-60.)/60., 0., 1.)
    first = first**2*(3.-2.*first)
    second = second**2*(3.-2.*second)
    interpolation = np.stack((1.-first, first-second, second), axis=0)
    return np.einsum("nhm,ht->nmt", anchors, interpolation)


def forecast_weights(policy, features):
    name = policy["variant"]
    score = conditional_cost(policy, features)
    if name == "M7":
        # Fit target order is model-major then horizon; select across the models.
        cost = score.reshape(-1, len(MODELS), 3).transpose(0, 2, 1)
        return horizon_weights(soft_weights(cost, policy["config"]["temperature"]))
    if name == "M6":
        chosen = soft_weights(score, policy["config"]["temperature"])
    else:
        chosen = np.eye(len(MODELS))[score.argmin(axis=1)]
    return np.broadcast_to(chosen[..., None], (len(chosen), len(MODELS), 24))


def blend(paths, weight):
    if paths.shape != weight.shape or not np.isfinite(paths).all() or (paths <= 0.).any():
        raise ValueError("Invalid candidate trajectories")
    if (weight < 0.).any() or not np.allclose(weight.sum(axis=1), 1., rtol=0., atol=1e-10):
        raise ValueError("Weights must be finite convex weights")
    output = (paths * weight).sum(axis=1)
    if ((output < paths.min(axis=1)-1e-8) | (output > paths.max(axis=1)+1e-8)).any():
        raise AssertionError("Forecast escaped the source trajectory envelope")
    return output


def smoothness(origin, prediction, target, paths, jump_limit):
    """Source-envelope and discrete motion diagnostics for any number of sources."""
    velocity = np.diff(np.column_stack((origin, prediction)), axis=1)/5.
    actual = np.diff(np.column_stack((origin, target)), axis=1)/5.
    acceleration = np.diff(velocity, axis=1)/5.
    actual_acceleration = np.diff(actual, axis=1)/5.
    source_origin = np.broadcast_to(origin[:, None, None], (len(origin), len(MODELS), 1))
    source_velocity = np.diff(np.concatenate((source_origin, paths), axis=2), axis=2)/5.
    steps = np.abs(velocity).max(axis=1)*5.
    return {"velocity_mae": np.abs(velocity-actual).mean(),
            "acceleration_mae": np.abs(acceleration-actual_acceleration).mean(),
            "mean_abs_acceleration": np.abs(acceleration).mean(),
            "max_step_mg_dl": steps.max(), "p99_step_mg_dl": np.quantile(steps, .99),
            "large_step_windows": int((steps>jump_limit).sum()),
            "outside_source_envelope_windows": int(((prediction<paths.min(axis=1)-1e-8)|
                                                     (prediction>paths.max(axis=1)+1e-8)).any(axis=1).sum()),
            "velocity_exceeds_source_windows": int((np.abs(velocity)>np.abs(source_velocity).max(axis=1)+1e-8).any(axis=1).sum()),
            "seam30_abs_acceleration": np.abs(acceleration[:,5]).mean(),
            "seam60_abs_acceleration": np.abs(acceleration[:,11]).mean(),
            "invalid_windows": int((~np.isfinite(prediction)|(prediction<=0.)).any(axis=1).sum())}
