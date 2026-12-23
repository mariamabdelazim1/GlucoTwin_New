# Final recommendation

Best 60-minute high-glucose threshold accuracy: **W7** (49.04%). Best low-glucose threshold accuracy: **W2** (65.10%). Best balanced MAE: **W3** (25.93 mg/dL).

Only **W1** passed every pooled seed-42 guardrail. W1 improved both extreme ranges versus A0 at 60 minutes: low MAE 19.99→19.70, low accuracy 62.35%→63.14%, high MAE 44.73→42.90, and high accuracy 46.55%→47.34%.

W1 did not cause high-range overprediction: high bias remained negative (-38.03 mg/dL), although it was less negative than A0 (-41.18). It did increase 60-minute false-high alarms from 269 to 310 and false-low alarms from 34 to 38, both within the frozen rate guardrails. Normal-range MAE worsened by 0.09 mg/dL. Overall MAE improved by 0.07 mg/dL at 60 minutes, worsened by 0.07 mg/dL at 120 minutes, and improved by 0.03 mg/dL across the full trajectory.

W1 reduced patient-level balanced MAE for three of the four patients with all three target ranges. Overall MAE improved for two of six. The patient-macro overall MAE rose by 0.23 mg/dL, with a patient-bootstrap interval of −0.25 to +0.92 mg/dL. The shortest validation series worsened by 1.86 mg/dL and accounted for most of the mean patient-level deterioration. W1 was evaluated at seed 42. W2 and W3 improved known-input balanced MAE versus A1 at each of the three seeds, while both exceeded the false-high rate limit at seed 42.

The strong normal-target majority (development 82.58% and validation 89.54% at 60 minutes), high underprediction, and low overprediction support data imbalance as a contributor. Deployment degradation and horizon/transition effects show it is not the only limitation.

**Recommendation: retain A0 as the application model. Investigate W1 further as a research candidate; do not promote it.**

Phase 2 should recover the exact original fine-tune source and checkpoint-matching dataset if possible, repeat W1 across seeds 123 and 2026, use patient-grouped cross-validation, and test a narrower region around W1 before considering transition- or slope-aware objectives. Testing patients should remain sealed until a candidate and protocol are frozen.
