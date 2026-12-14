#!/usr/bin/env python3
"""Representative local forecast-sensitivity identifiability diagnostics."""
from common import *

HOURS = [2, 4, 6, 12, 24, 48]


def diagnostics(matrix):
    standardized = (matrix - matrix.mean(0)) / np.maximum(matrix.std(0), 1e-12)
    singular = np.linalg.svd(standardized, compute_uv=False)
    tolerance = singular[0] * max(standardized.shape) * np.finfo(float).eps
    effective_rank = int((singular > tolerance).sum())
    condition = float(singular[0] / max(singular[-1], 1e-12))
    correlation = np.corrcoef(standardized, rowvar=False)
    vif = np.diag(np.linalg.pinv(correlation))
    return effective_rank, condition, float(np.max(vif)), singular


def main():
    loaded, frame, _ = load_contract()
    selected, histories, clocks, random_clocks, gh, replay, future, _ = long_arrays(frame)
    run_table = pd.read_csv(RESULTS / "final_runs.csv")
    specs = [("A0", 0, build_model("A0", loaded))]
    for kind in ["A1", "T1", "T2"]:
        row = run_table[(run_table.model == kind) & (run_table.seed == 42)].iloc[0]
        specs.append((kind, 42, torch.load(REPO / row.checkpoint, map_location="cpu", weights_only=False)["model"]))
    metric_rows, similarity_rows = [], []
    for kind, seed, model in specs:
        model.eval()
        with torch.inference_mode():
            theta = model(histories, selected_clock(kind, clocks, random_clocks))
            sensitivities = []
            for j, parameter in enumerate(PARAMS):
                plus = theta.clone(); minus = theta.clone()
                plus[:, j] = torch.minimum(theta[:, j] * 1.01, torch.tensor(float(UPPER[j])))
                minus[:, j] = torch.maximum(theta[:, j] / 1.01, torch.tensor(float(LOWER[j])))
                state_plus = initialize_state(gh, replay, plus, 70., 5)
                state_minus = initialize_state(gh, replay, minus, 70., 5)
                pred_plus = predict_from_state(state_plus.state, plus, future, 70., 5).glucose_mg_dl
                pred_minus = predict_from_state(state_minus.state, minus, future, 70., 5).glucose_mg_dl
                denominator = (torch.log(plus[:, j]) - torch.log(minus[:, j])).unsqueeze(1)
                sensitivities.append(((pred_plus - pred_minus) / denominator).numpy())
        sensitivity = np.stack(sensitivities, axis=-1)  # episodes, time, parameters
        for hours in HOURS:
            matrix = sensitivity[:, hours * 12 - 1, :]
            rank, condition, max_vif, singular = diagnostics(matrix)
            metric_rows.append({"model": kind, "seed": seed, "horizon_hours": hours,
                                "episodes": len(selected), "patients": selected.patient_id.nunique(),
                                "effective_rank": rank, "condition_number": condition,
                                "maximum_vif": max_vif, "largest_singular_value": singular[0],
                                "smallest_singular_value": singular[-1]})
            for a in range(len(PARAMS)):
                for b in range(a + 1, len(PARAMS)):
                    x, y = matrix[:, a], matrix[:, b]
                    cosine = float(np.dot(x, y) / max(np.linalg.norm(x) * np.linalg.norm(y), 1e-12))
                    similarity_rows.append({"model": kind, "seed": seed, "horizon_hours": hours,
                                            "parameter_1": PARAMS[a], "parameter_2": PARAMS[b],
                                            "cosine_similarity": cosine})
        print("identifiability", kind, flush=True)
    pd.DataFrame(metric_rows).to_csv(RESULTS / "identifiability_metrics.csv", index=False)
    pd.DataFrame(similarity_rows).to_csv(RESULTS / "sensitivity_similarity.csv", index=False)


if __name__ == "__main__":
    main()
