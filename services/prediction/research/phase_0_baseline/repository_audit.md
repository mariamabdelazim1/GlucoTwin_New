# Repository audit and baseline inventory

Audit target: commit `ae520190b883dd26d1521119f67b8380ea46c924` on branch `onboarding-redesign`. The worktree initially had no modified or untracked files and was one commit ahead of `origin/onboarding-redesign`.

## Directory map

| Area | Path | Role |
|---|---|---|
| Native model | `services/prediction/optimize.py` | Feature contract, GRU encoder, differentiable Hovorka equations, window generation, residual-diagnostic code |
| Integrity adapter | `services/prediction/final_model_adapter.py` | Pins source/checkpoint/dataset hashes; validates metadata; exposes parameter inference |
| Production checkpoint | `services/prediction/baseline/model.pt` | Current high-glucose-weighted fine-tune checkpoint |
| Local dataset | `services/prediction/model_ready_5min.parquet` | Only model-ready dataset in this checkout; not byte-compatible with checkpoint |
| Bolus optimizer | `services/prediction/bolus_optimization/` | Stateful Hovorka simulation, candidate scoring, configuration, episode replay, validation |
| Basal optimizer | `services/prediction/basal_optimization/` | Episode preparation, 48-hour candidate generation/simulation, reliability gates; no final ranking/scoring implementation |
| Stored prediction artifacts | `services/prediction/results/` | Validation/test summaries, bolus results, basal diagnostics, residual artifacts |
| Parent experiment | sibling `attempts/GlucoTwin_GRU_Hovorka/` | Original training source, parent checkpoint outputs, held-out predictions and parameters |
| Data-generation experiment | sibling `attempts/GlucoTwin_Padova/` | Simulator runner, provenance, data dictionary, and isolated `simglucose` source |
| App/API | `apps/`, `services/api/` | UI/API code; no evidence that the Python predictor is wired into an active endpoint |

## Dependency and runtime status

- Host `python3` is 3.11.7 and lacks PyTorch.
- The usable evaluation interpreter is `/opt/anaconda3/bin/python` 3.13.9 with PyTorch 2.14.1, NumPy 2.3.5, pandas 2.3.3, PyArrow 26.0.1, scikit-learn 1.7.2, SciPy 1.16.3, Matplotlib 3.10.6, and Seaborn 0.13.2.
- Apple MPS is built and available; CUDA is unavailable. Audit scripts ran on CPU for reproducibility.
- Machine: Apple arm64, 10 logical CPUs, 16 GB RAM.
- Root `requirements.txt` is a sparse application dependency list and does not pin the scientific model stack. The preserved parent experiment has its own environment history but not a lockfile sufficient to recreate every training package exactly.

## Checkpoints and artifacts

| Artifact | SHA-256 / status | Interpretation |
|---|---|---|
| `baseline/model.pt` | `0b27f4…1a8ac` | Current protected checkpoint; model loads and metadata validates |
| Parent checkpoint | `23a2bb…d553` | Original checkpoint referenced by current checkpoint; source/results retained in sibling attempt |
| Current checkpoint expected data | `95b201…3d1d` | No matching local file found |
| Current local parquet | `21e9fd…4017` | Structurally valid but incompatible with protected checkpoint |
| Native source | `7b2dfb…9c28` | Matches adapter's protected source hash |
| Residual model | present, disabled by saved selection | Diagnostic only; not used in physiological candidate scoring |

The current checkpoint says it is a 15-epoch fine-tune from the parent checkpoint, with best epoch 15, learning rate 0.00025, batch size 2048, seed 42, 70 kg, five solver substeps, `high_weight=2.0`, and validation selection on a first-hour range-balanced objective plus guardrails. The exact fine-tune training loop and complete loss definition are absent from this checkout. The header in current `optimize.py` says “1.25x,” while the checkpoint says `2.0`; therefore the checkpoint metadata is authoritative and the fine-tune code provenance is incomplete.

## Existing baseline results

1. Preserved parent-checkpoint held-out results: 12,882 test episodes across six patients, with full 24-step predictions and inferred parameters. These are the only rigorous held-out forecast outputs available, but they do not evaluate the current checkpoint.
2. Preserved current-checkpoint basal diagnostic: one 48-hour replay for each of five development patients. It explicitly used the mismatched local dataset, so it is a development diagnostic rather than a strict baseline.
3. Preserved current-checkpoint bolus experiment: 3,949 matched development/validation episodes across 23 patients. It explicitly overrode the dataset mismatch and both arms are simulator-generated counterfactuals.
4. No completed basal optimization ranking/recommendation baseline exists. The basal package stops at candidate simulation and reliability assessment.

## Test and documentation status

- Bolus and basal packages contain substantial unit/integration tests for tensor contracts, event handling, solver validity, candidate isolation, and configuration.
- There was no single baseline audit that joined architecture, provenance, forecast metrics, parameter behavior, long-horizon drift, and optimizer assumptions. This Phase 0 directory supplies that layer.
- The strongest existing safeguard is the final-model adapter's source/checkpoint/dataset hash validation. The weakest provenance area is the missing exact fine-tune training implementation and unavailable compatible dataset.
