# Glucose-range weighted loss experiment

This isolated package evaluates whether additional target-range weighting improves the frozen GRU–Hovorka model. It does not modify production inference, the bolus optimizer, the basal optimizer, or `baseline/model.pt`.

Results are exploratory because the only available model-ready parquet has SHA-256 `21e9fd…4017`, while the checkpoint records `95b201…3d1d`. The research loader permits only this exact mismatch pair after the production verifier rejects it and after schema, split, timestamp, feature, unit, and temporal checks pass.

Run from the repository root with the Anaconda scientific environment:

```bash
python services/prediction/research/glucose_range_weighting/run_experiment.py --all
python -m pytest services/prediction/research/glucose_range_weighting/tests -q
```

Use `--baseline-only` to rerun A0 and write its report before training. The runner uses PyTorch, NumPy, pandas, PyArrow, matplotlib, scikit-learn, joblib, threadpoolctl and tabulate. Tests also require pytest. The archived Phase 4 benchmark timed ten simulator repetitions at 2.29 seconds on CPU and 5.03 seconds on MPS at batch size 256. This run used CPU with one thread and compiled RK4.

Resume is enabled by default. Large checkpoints and raw prediction arrays stay under ignored `outputs/checkpoints/` and `outputs/predictions/`. Aggregate JSON/CSV, reports, and plots are committed.

The frozen configuration is in `experiment_config.json`; selection rules and reconstruction assumptions are in `model_selection_protocol.md`.

## Phase 2

```bash
python services/prediction/research/glucose_range_weighting/run_phase2.py --train-seed 42
python services/prediction/research/glucose_range_weighting/run_phase2.py --train-seed 123
python services/prediction/research/glucose_range_weighting/run_phase2.py --train-seed 2026
python services/prediction/research/glucose_range_weighting/run_phase2.py --report
```

Phase 2 reuses the committed A0, A1 and seed-42 W1 evaluations. Each seed can run independently and resume from its last completed epoch. The local Phase 2 checkpoint and evaluation caches live under ignored `outputs/phase2/`. See [the Phase 2 protocol](phase2_protocol.md) for update matching and [the report](PHASE_2_REPORT.md) for the results.

## Phase 3

```bash
python services/prediction/research/glucose_range_weighting/run_phase3.py --calibrate
python services/prediction/research/glucose_range_weighting/run_phase3.py --train-seed 42
python services/prediction/research/glucose_range_weighting/run_phase3.py --train-seed 123
python services/prediction/research/glucose_range_weighting/run_phase3.py --train-seed 2026
python services/prediction/research/glucose_range_weighting/run_phase3.py --evaluate-references
python services/prediction/research/glucose_range_weighting/run_phase3.py --report
```

Training resumes from ignored `outputs/phase3/` checkpoints. Reference diagnostics use archived Phase 1 trajectories when available and replay the saved Phase 1/2 checkpoints otherwise. The resulting historical MAE is checked against the committed evaluations. See the [protocol](phase3_protocol.md) and [report](PHASE_3_REPORT.md).

## Phase 4

```bash
python services/prediction/research/glucose_range_weighting/run_phase4.py --prepare
python services/prediction/research/glucose_range_weighting/run_phase4.py --train-seed 42
python services/prediction/research/glucose_range_weighting/run_phase4.py --train-seed 123
python services/prediction/research/glucose_range_weighting/run_phase4.py --train-seed 2026
python services/prediction/research/glucose_range_weighting/run_phase4.py --report
```

Training can run independently by seed or by seed and `--family A1` / `--family T4`. Each run resumes from its last completed epoch under ignored `outputs/phase4/`. See the [mining protocol](phase4_protocol.md) and [report](PHASE_4_REPORT.md).

## Phase 5

```bash
python services/prediction/research/glucose_range_weighting/run_phase5.py --prepare
python services/prediction/research/glucose_range_weighting/run_phase5.py --train-seed 42
python services/prediction/research/glucose_range_weighting/run_phase5.py --train-seed 123
python services/prediction/research/glucose_range_weighting/run_phase5.py --train-seed 2026
python services/prediction/research/glucose_range_weighting/run_phase5.py --benchmark
python services/prediction/research/glucose_range_weighting/run_phase5.py --report
```

Pass `--variant P3` or repeated variant flags to split the grid. Run the inference benchmark after the training workers exit. Checkpoints and temporary benchmark data are under ignored `outputs/phase5/`. See the [preprocessing audit and protocol](phase5_protocol.md) and [report](PHASE_5_REPORT.md).

## Phase 5.5 — low-glucose recovery

Run from this research directory with the existing Phase 5 experiment inputs and local A1, T4 and P3 checkpoints.

```bash
python run_phase5_5.py --prepare
python run_phase5_5.py --controls
python run_phase5_5.py --train-seed 42
python run_phase5_5.py --train-seed 123
python run_phase5_5.py --train-seed 2026
python run_phase5_5.py --report
```

The [protocol](phase5_5_protocol.md) describes the baseline audit, frozen loss settings and ranking. The [report](PHASE_5_5_REPORT.md) compares both forecast modes. Use repeatable `--variant` flags to run a subset. Training resumes from completed epochs in the ignored output directory.

## Phase 6 — physiological diagnostics

Run `python run_phase6.py` here with the Phase 5.5 reference checkpoints and SciPy, Numba and threadpoolctl available. The optional `--weight-export` points to the matching Padova weighted Parquet beside its audit JSON. Use `--report-only` to render the committed aggregates. See the [protocol](phase6_protocol.md) and [report](PHASE_6_REPORT.md).

## Phase 7 — personalized carbohydrate absorption timing

Run `python run_phase7.py` here with the existing R3 checkpoints. The `--screen` and `--validate` flags run selection and locked validation separately. Use `--report-only` to render the saved results. See the [protocol](phase7_protocol.md) and [report](PHASE_7_REPORT.md).

## Phases 8 and 9 — retraining and adaptive timing

Run `python run_phase8.py --fold 1` and repeat for folds 2 and 3. When all nine retrained fits finish, run `python run_phase8.py --report`. The Phase 9 development screen needs the local Phase 8 checkpoints. Run `python run_phase9.py --screen` followed by `python run_phase9.py --validate`. Use `--report` to render the saved Phase 9 results. See the [protocol](phase9_protocol.md), [Phase 8 report](PHASE_8_REPORT.md) and [Phase 9 report](PHASE_9_REPORT.md).

The starting checkout was `hosting_backend` at `447d90ea1ade3641ca91e9b21ee98d5e44d51e02`. Local `mariam` started at `ac43ec0a503897428125bd1ff6ec5afacc527c69` after fetching remote `mariam` at `bb17fa6e20bc17bcfbf9de6783a70879cb2986b8`. Pulling `mariam` required no update. Integrating `origin/main` fast-forwarded the branch 22 commits to `9391d36d728ee70bd91b0e8b67a8d395f9d27d4c`, the research run's base.

## Phase 10 — independent evaluation of frozen G2

See the [pre-outcome protocol](phase10_protocol.md), [hash lock](phase10_protocol.json) and [report](PHASE_10_REPORT.md). The runner uses the frozen A0, A1 and R3 checkpoints, the local research Padova dataset for matched validation, and the hash-locked clinical archive. It records the independent evaluation start in the ignored predictions directory before opening the clinical outcome columns. The reserved Padova testing rows are excluded. In the original run workspace, `python run_phase10.py --report` renders the report again from derived metrics.

## Phase 10.5 — final Padova testing

The [protocol](phase10_5_protocol.md) and [hash lock](phase10_5_protocol.json) predate access to the six original Padova testing patients. The runner `run_phase10_5.py --test` accepts only the canonical local Parquet and the locked checkpoints. It records the testing start before reading patient rows. The original workspace can render the [report](PHASE_10_5_REPORT.md) again with `run_phase10_5.py --report` using derived metrics.

The locked run completed all forecasts and staged the derived metrics. Report generation initially omitted the applied-fraction column expected by the Phase 9 diagnostic. The final renderer joins the measured fractions from the application audit and regenerates the tables from those saved metrics. The protocol commit remains the reference for the frozen forecast execution.

## Phase 11 — gastric personalization on A0

Use `run_phase11.py --pretest` for development selection and validation confirmation under the [frozen protocol](phase11_protocol.md). Use `--lock` to record the selection, then commit that lock before running `--test` on the reserved Padova patients. The test runner checks the Phase 10.5 window and input digests and marks the retest start before reading outcomes. In the run workspace `--report` renders the [full comparison](PHASE_11_REPORT.md) from the staged metrics.

## Phase 12 — insulin absorption personalization on A0

Use `run_phase12.py --pretest` for patient-disjoint development screening and validation in the [protocol](phase12_protocol.md). Commit the result of `--lock` before `--test`. The runner verifies the Phase 10.5 Padova windows and reproduces the frozen Phase 11 controls. Use `--report` in the evaluation workspace for the [complete report](PHASE_12_REPORT.md).

## Phase 13 — meal-specific gastric personalization

Use `run_phase13.py --pretest` to evaluate the patient-disjoint development folds and fixed validation choices in the [protocol](phase13_protocol.md). Commit the result of `--lock` before `--test`. The test runner verifies the Phase 10.5 window and input digests. Run `--report` in the evaluation workspace to render the [comparison](PHASE_13_REPORT.md) from derived metrics.

## Phase 14 — patient-specific residual correction

Use `run_phase14.py --develop` for the [development screen and diagnostic protocol](phase14_protocol.md). Run `--lock` and commit the selected settings before `--validate` reads the validation split. The runner only reads development or validation patients. Use `--report` in the evaluation workspace to render the [validation comparison](PHASE_14_REPORT.md) from derived metrics.

## Phase 15 — gated R4 residual correction

Run `run_phase15.py --develop` for the patient-disjoint gate screen under the [protocol](phase15_protocol.md). Commit the result of `--lock` before `--validate` opens the validation split. The runner holds the Phase 14 references fixed and excludes testing patients. Run `--report` to render the [validation report](PHASE_15_REPORT.md) from derived metrics.

## Phase 15.5 — frozen Padova retest

The [protocol](phase15_5_protocol.md) freezes A0, A0+G2, R4 and P15-G5. The runner requires the committed [test lock](phase15_5_lock.json) for `run_phase15_5.py --test`, checks the Phase 10.5 window digests and verifies A0/A0+G2 against archived Phase 11 testing metrics. Use `--report` in the evaluation workspace to regenerate the [report](PHASE_15_5_REPORT.md) from derived metrics.

## Phase 16 — horizon-specific residual correction

Run `run_phase16.py --develop` for the patient-disjoint screen and nested H3 fits under the [protocol](phase16_protocol.md). Commit the result of `--lock` before `--validate`. This phase reads development and validation patients only. Run `--report` in the evaluation workspace to render the [comparison](PHASE_16_REPORT.md) from derived metrics.

## Phase 17 — forecast error and future-input diagnosis

Run `run_phase17.py --evaluate` for the frozen P15-G5 factorial under the [diagnostic protocol](phase17_protocol.md). The runner reads development and validation only and checks the deployment and complete-input forecasts against Phase 15. Use `--report` for the [report](PHASE_17_REPORT.md) from the aggregate CSVs.

## Phase 19.1 — physiological timing and state diagnosis

Run `run_phase19_1.py --evaluate` for the frozen forecasts, aligned state traces, bounded sensitivities and stratified retrospective fits in the [protocol](phase19_1_protocol.md). The runner reads only development and validation. Run `--report` to render the [diagnostic report](PHASE_19_1_REPORT.md) from the aggregate CSVs.
