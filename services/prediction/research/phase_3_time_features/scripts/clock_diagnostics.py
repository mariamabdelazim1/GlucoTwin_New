#!/usr/bin/env python3
"""Diagnostics establishing whether trained T1 models use aligned clock inputs."""
from common import *
from evaluate import metrics

HORIZONS = [5, 30, 60, 120, 240]


def macro_metrics(error, records):
    per_patient = [metrics(error[np.asarray(list(idx))]) for idx in records.groupby("patient_id").groups.values()]
    return {key: float(np.mean([row[key] for row in per_patient])) for key in
            ["mae_mg_dl", "rmse_mg_dl", "bias_mg_dl", "median_ae_mg_dl", "p90_ae_mg_dl", "p95_ae_mg_dl", "failure_rate"]}


def main():
    loaded, frame, _ = load_contract()
    dataset, records = build_windows(frame, "validation", 48, 256, 42)
    histories, clocks, random_clocks, future, target = dataset.tensors
    runs = pd.read_csv(RESULTS / "final_runs.csv")
    runs = runs[runs.model == "T1"]
    ablations, usage, sweeps = [], [], []

    for row in runs.itertuples():
        payload = torch.load(REPO / row.checkpoint, map_location="cpu", weights_only=False)
        model = payload["model"].eval()
        variants = {"aligned": clocks, "zero_ood": torch.zeros_like(clocks),
                    "shift_plus_3h": torch.from_numpy(np.stack([rotate_clock(x.numpy(), 180) for x in clocks])),
                    "shift_plus_6h": torch.from_numpy(np.stack([rotate_clock(x.numpy(), 360) for x in clocks])),
                    "shift_plus_12h": torch.from_numpy(np.stack([rotate_clock(x.numpy(), 720) for x in clocks])),
                    "random_episode_shift": random_clocks}
        with torch.inference_mode():
            for variant, clock in variants.items():
                theta = model(histories, clock)
                known = optimize.simulate(histories, future, theta, 70., 5).numpy()
                deployment_inputs = future.clone(); deployment_inputs[:, 1:, 1:] = 0
                deployment = optimize.simulate(histories, deployment_inputs, theta, 70., 5).numpy()
                for scenario, prediction in [("known_future_inputs", known), ("deployment_no_new_events", deployment)]:
                    for minutes in HORIZONS:
                        step = minutes // 5
                        error = prediction[:, step - 1] - target[:, step - 1].numpy()
                        ablations.append({"model": "T1", "seed": int(row.seed), "variant": variant,
                                          "scenario": scenario, "horizon_minutes": minutes,
                                          "aggregation": "patient_macro", "patients": 6, "origins": len(records),
                                          **macro_metrics(error, records)})

        weight = model.clock_input_weights.detach()
        sine_norm = float(weight[:, 0].norm()); cosine_norm = float(weight[:, 1].norm())
        batch_h = histories[:256].clone(); batch_c = clocks[:256].clone().requires_grad_(True)
        theta = model(batch_h, batch_c)
        prediction = optimize.simulate(batch_h, future[:256], theta, 70., 5)
        loss = (prediction[:, 23] - target[:256, 23]).abs().mean()
        gradient = torch.autograd.grad(loss, batch_c)[0]
        usage.append({"model": "T1", "seed": int(row.seed), "sine_weight_norm": sine_norm,
                      "cosine_weight_norm": cosine_norm, "combined_weight_norm": float(weight.norm()),
                      "sine_to_cosine_ratio": sine_norm / cosine_norm,
                      "input_gradient_mean_abs": float(gradient.abs().mean()),
                      "input_gradient_l2": float(gradient.norm()),
                      "initial_combined_weight_norm": 0.0})

        selected, long_h, long_c, _, gh, replay, long_future, _ = long_arrays(frame)
        chosen = [next(iter(indices)) for indices in selected.groupby("patient_id").groups.values()]
        with torch.inference_mode():
            for index in chosen:
                base_clock = long_c[index].numpy()
                boundary_minutes = (np.arctan2(base_clock[-1, 0], base_clock[-1, 1]) % (2*np.pi)) * 1440 / (2*np.pi)
                for hour in range(24):
                    swept = torch.from_numpy(rotate_clock(base_clock, hour * 60 - boundary_minutes)).unsqueeze(0)
                    hist = long_h[index:index+1]; theta = model(hist, swept)
                    state = initialize_state(gh[index:index+1], replay[index:index+1], theta, 70., 5)
                    prediction = predict_from_state(state.state, theta, long_future[index:index+1, :24], 70., 5).glucose_mg_dl[0]
                    record = {"model": "T1", "seed": int(row.seed), "patient_id": selected.iloc[index].patient_id,
                              "episode_origin": selected.iloc[index].origin, "assigned_boundary_hour": hour,
                              "state_l2_norm": float(state.state.norm()), "glucose_30m": float(prediction[5]),
                              "glucose_60m": float(prediction[11]), "glucose_120m": float(prediction[23])}
                    record.update({parameter: float(theta[0, j]) for j, parameter in enumerate(PARAMS)})
                    sweeps.append(record)

    pd.DataFrame(ablations).to_csv(RESULTS / "clock_ablation.csv", index=False)
    pd.DataFrame(usage).to_csv(RESULTS / "clock_usage.csv", index=False)
    pd.DataFrame(sweeps).to_csv(RESULTS / "clock_sweep.csv", index=False)
    print(f"saved {len(ablations)} ablations, {len(usage)} usage rows, {len(sweeps)} sweep rows")


if __name__ == "__main__":
    main()
