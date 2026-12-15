#!/usr/bin/env python3
"""Record the Phase 8C execution gate without modifying either optimizer."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve(); ROOT = HERE.parents[1]; PREDICTION = HERE.parents[3]
RESULTS = ROOT / "results"


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    basal = PREDICTION / "basal_optimization"
    bolus = PREDICTION / "bolus_optimization"
    evidence = {
        "phase_8c_status": "blocked",
        "independent_reference_simulator_available": True,
        "O0_reference_policy_available": True,
        "basal": {
            "status": "blocked",
            "reason": "The existing basal package has candidate generation, simulation diagnostics and reliability gates but no final scoring/ranking/selection implementation; O1/O2 basal policies cannot be formed without inventing optimizer behavior.",
            "candidate_generation_sha256": sha(basal / "candidate_generation.py"),
            "preparation_sha256": sha(basal / "preparation.py")
        },
        "bolus": {
            "status": "blocked",
            "reason": "The existing bolus optimizer evaluates and selects candidates inside the Hovorka prediction simulator. Its DecisionSnapshot requires Hovorka state and parameters, and no unchanged adapter exists that applies those selected actions to matched independent UVA/Padova snapshots for O1/O2. Reusing Hovorka outcomes as truth is explicitly prohibited.",
            "candidate_search_sha256": sha(bolus / "candidate_search.py"),
            "scoring_sha256": sha(bolus / "scoring.py"),
            "snapshot_contract_sha256": sha(bolus / "candidate_inputs.py")
        },
        "missing_requirements": [
            "a frozen basal scoring/ranking/selection policy",
            "a validated state/time/event adapter from the current optimizer DecisionSnapshot to matched independent UVA/Padova continuation snapshots",
            "an unchanged O1/O2 execution harness that injects A0 versus P2_fixed while applying selected actions to independent simulator truth",
            "predeclared failure/fallback semantics for cross-simulator optimizer execution"
        ],
        "optimizer_code_modified": False,
        "real_world_dosing_recommendations_generated": False,
        "clinical_safety_claim": False
    }
    (RESULTS / "optimizer_support_audit.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__": main()
