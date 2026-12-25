# Phase 5 protocol and preprocessing audit

## Native input path

The frozen encoder receives 288 completed five-minute history rows and one forecast-origin boundary row. The four columns are measured glucose in mg/dL, basal rate in U/hour, bolus in U per row, and announced carbohydrate in grams per row. In native A0 the completed history becomes 96 nonoverlapping triplets. Each bin takes the mean of glucose and basal rate and the sum of bolus and carbohydrate divided by three. The boundary row is appended once at its original resolution. The frozen development normalization is applied before a two-layer 64-unit GRU, followed by a readout of the last activation and the sequence mean to infer seven bounded physiological parameters.

The event columns in a 15-minute GRU token are five-minute-equivalent quantities. Multiplying by three recovers total units or grams. Basal rate times 15/60 recovers units. The origin row contributes no elapsed history time. Pooling drops glucose order, stepwise rates, peaks, troughs, and exact meal and bolus offsets or multiplicity inside a bin. The original normalization does not recover those details.

The simulator still gets the original five-minute history and future inputs. Its six-hour initialization uses 72 raw completed intervals, applies insulin and carbohydrate as interval-start impulses, and aligns Q1 on raw measured boundaries. Deployment-proxy forecasts use scheduled basal and origin events, with later meal and bolus inputs suppressed. The live server uses its existing consumed-carbohydrate replay history. Phase 5 leaves both paths intact.

## Earlier research

The native recent_raw flag keeps the last 12 completed rows raw and appends the boundary once. It uses the same token construction as P1 and a uniform token-mean readout. The protected A0 records recent_raw=false. A search of tracked research, repository history and remote refs, and the local historical GRU–Hovorka / final-gated experiment notes found this code path and references to the disabled flag, but no matched T4 runs with the requested seeds, windows, and checkpoint selection rule. The archived time-feature experiments concern clock features. Reuse A0, A1 and T4 metrics and diagnostics from the phased benchmark.

## Frozen variants

| Variant | Completed history tokens | Added channels |
|---|---|---|
| P1 | 92 × 15 minutes, then 12 × 5 minutes | None |
| P2 | 84 × 15 minutes, then 36 × 5 minutes | None |
| P3 | 288 × 5 minutes | None |
| P4 | 96 × 15 minutes | Causal glucose slopes over 5, 15 and 30 minutes |
| P5 | 96 × 15 minutes | Within-bin last minus first, minimum, maximum and population standard deviation |

All variants append the same boundary row. P1–P3 preserve the four A0 input channels and all trained weights. The readout weights completed states by the duration they represent, preserving the original 96:1 total history-to-boundary weight. The boundary receives one original readout unit and stays zero-duration for event conservation. Each token still drives one GRU update, so resolution changes recurrent work as well as information content. P4/P5 keep the exact native readout and four-channel normalization. Added input connections in the first GRU layer start at zero. Original weights and biases remain intact. Test forecast parity for both new input projections on development windows before any optimization.

P4 slopes are differences divided by elapsed minutes, ending at the final sampled row in each completed bin or at the origin row. Missing early lags are excluded from development statistics and filled with normalized zero. P5 uses only the bin's three samples. The boundary has zero change and standard deviation, and its min and max equal its measured glucose. Fit added-channel means and scales to development tokens, with no validation or testing input.

## Training and evaluation

All five variants start from A0 and use T4's loss, frozen coefficient and optimizer configuration. A1's 2× high-target weight is retained. Match T4's same-seed total optimizer updates at 198/252/216 for seeds 42/123/2026, and retain its first-hour validation selection rule. Each selected epoch may differ. Reuse Phase 3/4 guardrails against A0/A1 and report paired comparisons against A0 and T4. Rank new variants by mean pooled known-input 60-minute balanced MAE, and count seed and patient wins separately. Testing patients stay excluded.

Cost includes per-run wall time across training and validation epochs and a separate one-thread CPU benchmark after training. Benchmark the seed-42 topology/checkpoint at batch sizes 1 and 128 for encoder-only and encoder-plus-120-minute RK4 inference. Use the same validation histories per configuration, exclude warmup and compilation, and report the median of seven timings per stage. Archived control training times come from their original runs and may reflect different machine contention.
