# Phase 15 — gated R4 residuals

## Frozen forecasts and causal inputs

Use only the original Padova Parquet with its established research-only hash exception. Read development patients for screening, commit the selected configurations, then read validation patients. Testing patients stay unopened. A0, A0+G2 and Phase 14 R4/R5 are frozen references. All new gates multiply the frozen R4 additive output correction by a factor from zero to one, with no simulator, GRU, gastric correction or dose optimizer changes. Phase 15 uses the explicit names P15-G1 through P15-G5. A0+G2 retains its gastric meaning.

Use the same causal decisions in both evaluation modes. Every trajectory feature comes from the A0+G2 forecast generated at the origin with origin-known inputs and held basal, which matches the frozen Padova deployment proxy. A known-input oracle forecast can receive a correction, but its future therapy cannot influence the gate. Historical updates use only the same patient's fully released 120-minute forecasts. Observed origin CGM, its measured recent 15-minute slope, and the already-generated causal prediction are available at decision time. No gate uses current actual forecast targets.

## Gate families and development ranking

- P15-G1 blocks upward correction at observed low glucose or when any point of the causal prediction drops below the specified floor. Screen floors of 70, 85 and 100 mg/dL.
- P15-G2 attenuates corrections that oppose the observed recent glucose direction. Use the locked slope/floor alternatives to vary how fast that attenuation takes effect.
- P15-G3 attenuates corrections that oppose the forecast's trajectory from the origin and tapers upward corrections near the lower glucose range along that trajectory.
- P15-G4 requires consistent residual signs at the forecast step and positive prequential R4 gains. Compute both using completed same-patient and same-trend outcomes. Attenuate by historical support. Screen three support and sign-agreement thresholds.
- P15-G5 screens pairs of the four distinct gates. Blend them with positive, confidence-weighted past gains relative to ungated R4, with extra endpoint weight for actual out-of-range glucose. Use the stricter component when neither has supported gains. If a pair includes P15-G1, preserve its low block. Choose one the development folds support.

Use the three original patient-disjoint development folds across 17 patients. The frozen A0 was trained on these patients. When holding a fold out, rank settings on the other two folds before scoring the held fold. Within each family, prioritize the number of fold/mode cells that retain R4 high accuracy and MAE while matching A0+G2 low accuracy and recall. Break ties by low-recovery checks, retained R4 high/MAE checks, mean high accuracy versus A0+G2, equal-patient balanced accuracy, mean MAE and fixed rule ID. Select the final five configurations from all development folds and commit the settings and evidence before opening validation. Do not revise settings on the six validation patients.

## Outcomes

Use the same 10,881 Padova validation windows and both original forecast modes. Confirm A0, A0+G2, R4 and R5 reproduce Phase 14. Report 30/60/120-minute MAE, overall and range-specific accuracy, recall and false/missed calls, patient metrics and normal-to-high and normal-to-low transitions. Accuracy is strict absolute error below 22 mg/dL for actual low and normal and below 30 mg/dL for actual high. Compare each variant against A0+G2 and R4. Keep original A0/A1 guardrails and low-recovery checks, alongside the stricter Phase 11 outcome objective and Phase 15 retention/recovery goal. Use fixed reference forecast histories and keep this experiment separate from production. Retain prior test-exposure and dataset mismatch disclosures.
