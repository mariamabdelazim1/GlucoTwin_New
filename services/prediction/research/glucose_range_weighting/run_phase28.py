"""Phase 28 frozen offline bolus comparison on the archived Padova daily episodes."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from time import perf_counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

import evaluate_phase19_4 as e194
import evaluate_phase21 as e21
import rapid_trend_correction as rapid
import run_phase11 as phase11
import run_phase24 as phase24
import train_phase19_4 as t194
from adaptive_selection import historical_indicators
from carb_calibration import TG
from common import DATASET, ROOT, OUTPUTS, PREDICTION, FEATURES, build_model, optimize, read_json, sha256, verify_research_assets, write_json
from bolus_optimization.episodes import build_episode_definitions
from bolus_optimization.migrated_configuration import load_migrated_configuration
from bolus_optimization.physiology import initialize_state
from bolus_optimization.candidate_search import generate_bolus_candidates
from phase22_forecasts import verify_sources
from phase28_engine import advance_many, candidate_paths, historical_outstanding, select
from phase28_priors import build_priors, contexts, gated_offsets
from timing_state_diagnostics import replay_batch
from run_expanded_exploratory_bolus import METRICS

ARCHIVE = PREDICTION / "results/expanded_exploratory_20u_no_insulin_penalty_20261113_165200"
WORK = OUTPUTS / "phase28"
RESULTS = ROOT / "phase28"
NAMES = ("recorded", "A0", "S3", "R6-42", "R6-123", "R6-2026")
COLS = [*FEATURES, "consumed_carbs_g"]


def configuration():
    policy = load_migrated_configuration(PREDICTION / "bolus_optimization/migrated_selected_configuration.json")
    old = read_json(ARCHIVE / "effective_configuration.json")
    for name in ("trigger", "consumption", "refresh", "search", "scoring"):
        current = asdict(getattr(policy, name))
        expected = old[name]
        if name == "consumption":
            current["interval_fractions"] = list(current["interval_fractions"])
        for field, value in expected.items():
            if field != "intended_use" and current[field] != value:
                raise ValueError(f"Changed historical optimizer field {name}.{field}")
    doses = np.array([item.bolus_u for item in generate_bolus_candidates(policy.search)], dtype=np.float32)
    np.testing.assert_array_equal(doses, np.arange(41) * .5)
    assert policy.scoring.insulin_weight == 0. and policy.refresh.parameter_refresh_minutes == 120
    return policy, doses


def load_episodes():
    final, _ = verify_research_assets()
    frame = pd.read_parquet(DATASET, filters=[("split", "in", ["development", "validation"])])
    frame = frame.sort_values(["dataset", "patient_id", "timestamp"]).reset_index(drop=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    partial = ~frame.source_minute_count.eq(5)
    assert int(partial.sum()) == 1
    assert frame.loc[partial, "patient_id"].iloc[0] == "child#003"
    assert frame.groupby(["dataset", "patient_id"]).timestamp.diff().dropna().eq(pd.Timedelta(minutes=5)).all()
    clean = frame.loc[~partial].reset_index(drop=True)
    # Original Padova basal is constant at float32 precision. Midnight current
    # recorded boluses are all zero, so the archived origin-causal G5 gate
    # does not obtain a hypothetical or eventually recorded action.
    assert clean.assign(basal=clean.basal_rate_u_per_hour.astype(np.float32)).groupby("patient_id").basal.nunique().eq(1).all()
    midnight = clean.timestamp.dt.hour.eq(0) & clean.timestamp.dt.minute.eq(0)
    assert clean.loc[midnight, "bolus_u"].eq(0).all()
    definitions = [item for item in build_episode_definitions(clean) if item.eligible]
    inventory = pd.read_csv(ARCHIVE / "episode_inventory.csv")
    archived = inventory.loc[inventory.eligible].reset_index(drop=True)
    records = pd.DataFrame([asdict(item) for item in definitions])
    for field in ("episode_id", "dataset", "patient_id", "split", "patient_start_row"):
        np.testing.assert_array_equal(records[field], archived[field])
    np.testing.assert_array_equal(records.start_timestamp, pd.to_datetime(archived.start_timestamp))
    assert len(records) == 3950 and records.patient_id.nunique() == 23
    group = {key: value[COLS].to_numpy(dtype=np.float32, copy=True)
             for key, value in clean.groupby(["dataset", "patient_id"])}
    previous, events = [], []
    for d in definitions:
        rows = group[(d.dataset, d.patient_id)]
        start = d.patient_start_row
        previous.append(rows[start-288:start+1].copy())
        events.append(rows[start:start+288, 1:].copy())
    # No post-origin CGM is stored in the outcome executor.
    return final, records, np.stack(previous), np.stack(events)


def metrics(records, glucose, deliveries, egp, fail, counters, name):
    valid = fail == -1
    g = glucose[valid]
    values = records.loc[valid, ["episode_id", "dataset", "patient_id", "split"]].copy()
    values["model"] = name
    values["time_in_range_pct"] = ((g >= 70.) & (g <= 180.)).mean(axis=1) * 100.
    values["below_70_pct"] = (g < 70.).mean(axis=1) * 100.
    values["below_54_pct"] = (g < 54.).mean(axis=1) * 100.
    values["above_180_pct"] = (g > 180.).mean(axis=1) * 100.
    values["above_250_pct"] = (g > 250.).mean(axis=1) * 100.
    values["mean_glucose_mg_dl"] = g.mean(axis=1, dtype=np.float64)
    values["total_bolus_u"] = deliveries[valid].sum(axis=1, dtype=np.float64)
    values["negative_egp_pct"] = egp[valid].mean(axis=1) * 100.
    for field, counts in counters.items():
        values[field] = counts[valid]
    return values


def archive_reproduction(records):
    historical = pd.read_csv(ARCHIVE / "per_episode_metrics.csv")
    archived = pd.read_csv(ARCHIVE / "full/pair_verification.csv")
    ids = set(archived.loc[archived.pair_verification_pass, "episode_id"])
    assert len(ids) == 3949 and ids == set(historical.episode_id)
    assert set(records.episode_id) - ids == {"episode_003705"}
    # Recompute every metric from archived committed raw glucose and deliveries.
    raw = pd.read_parquet(ARCHIVE / "full/raw_glucose_trajectories")
    inputs = pd.read_parquet(ARCHIVE / "full/applied_interval_inputs", columns=["episode_id", "arm", "delivered_bolus_u"])
    raw = raw[raw.episode_id.isin(ids) & raw.completed_episode_intervals.gt(0)]
    inputs = inputs[inputs.episode_id.isin(ids)]
    assert raw.groupby(["episode_id", "arm"]).size().eq(288).all()
    assert inputs.groupby(["episode_id", "arm"]).size().eq(288).all()
    print("Archive columns:", list(raw.columns), flush=True)
    glucose_col = "glucose_mg_dl"
    g = raw[glucose_col]
    raw = raw.assign(time_in_range_pct=g.between(70,180)*100., below_70_pct=g.lt(70)*100.,
                     below_54_pct=g.lt(54)*100., above_180_pct=g.gt(180)*100.,
                     above_250_pct=g.gt(250)*100., mean_glucose_mg_dl=g)
    keys = ["episode_id", "arm"]
    aggregate = raw.groupby(keys)[list(METRICS[:-1])].mean().join(inputs.groupby(keys).delivered_bolus_u.sum().rename("total_bolus_u"))
    expected = historical.set_index(keys)[list(METRICS)].sort_index()
    pd.testing.assert_frame_equal(aggregate.sort_index(), expected, atol=1e-8, rtol=1e-8)
    macro = aggregate.reset_index().merge(historical[["episode_id", "patient_id"]].drop_duplicates(), on="episode_id").groupby(["arm", "patient_id"])[list(METRICS)].mean().groupby("arm").mean()
    print("Reproduced original 3949 paired metrics (equal patient)", macro.to_string(), flush=True)
    ref = pd.read_csv(ARCHIVE / "summary.csv").set_index("metric_key")
    for arm, field in (("recorded_bolus_baseline", "recorded_bolus_baseline"), ("optimized_bolus", "optimizer")):
        np.testing.assert_allclose(macro.loc[arm, list(METRICS)], ref.loc[list(METRICS), field], rtol=0., atol=1e-8)
    macro.to_csv(RESULTS / "archived_a0_reproduction.csv")
    aggregate.to_csv(WORK / "archive_reproduced.csv")
    return ids, historical


def priors(records, frozen):
    path = WORK / "causal_priors.npz"
    # Rebuild the recorded-only ledger from the locked sources on each run.
    evidence=build_priors(records,frozen)
    np.savez(path,ids=records.episode_id.to_numpy(str),**evidence)
    return evidence


def infer(model, history):
    return t194.parameters(model, torch.from_numpy(np.ascontiguousarray(history[:, :, :4])))


def replay_inputs(history):
    return np.ascontiguousarray(history[:, -73:, [0, 1, 2, 4]])


def run_arm(name, records, previous, events, base_model, selection_model, policy, doses, evidence,
            s3_plan, s3_rule, r6_rule, gateplan=None, residualplan=None, *,
            model_kind=None, recorded_arm=None, own_outcome=False, work=WORK):
    """Run the original episode protocol with either A0 or a model-specific outcome.

    Defaults reproduce Phase 28. In Phase 28.1 the physiological outcome
    uses the selected model's own initialization and scheduled parameters.
    Prediction-layer offsets remain exclusively in candidate scoring.
    """
    if model_kind is None:
        model_kind = "R6" if name.startswith("R6") else "S3" if name == "S3" else "A0"
    if recorded_arm is None:
        recorded_arm = name == "recorded"
    if model_kind not in ("A0", "S3", "R6"):
        raise ValueError(f"Unknown frozen physiological model {model_kind}")
    advanced = model_kind != "A0"
    use_r6 = model_kind == "R6"
    start = perf_counter()
    n = len(records)
    if not recorded_arm:
        # The optimizer needs no access to the recorded future insulin action.
        events = events.copy()
        events[:, :, 1] = 0.
    # Workspace contains measured prehistory and *only* subsequently simulated glucose.
    history = np.zeros((n, 577, 5), dtype=np.float32)
    history[:, :289] = previous
    history[:, 288, 2] = 0.
    initial = history[:, :289]
    theta = infer(base_model, initial)
    selection_theta = theta.copy()
    gastric_theta = theta.copy()
    meal_category = contexts(np.concatenate((previous[:, :288, 3], events[:, :, 2]), axis=1),
                             records.patient_start_row.to_numpy()-288)[:,288:]

    def refresh_selection(indexes, h, step):
        selection_theta[indexes] = infer(selection_model, h) if use_r6 else theta[indexes]
        gastric_theta[indexes] = theta[indexes]
        gastric_theta[indexes,TG] = np.clip(theta[indexes,TG]*evidence["g2"][indexes],
                                            optimize.LOWER[TG],optimize.UPPER[TG])
        multiplier = evidence["c4"][indexes,meal_category[indexes,step]]
        selection_theta[indexes,TG] = np.clip(selection_theta[indexes,TG]*multiplier,
                                               optimize.LOWER[TG],optimize.UPPER[TG])

    replay = replay_inputs(initial)
    initial_fallback = np.zeros(n, dtype=bool)
    fail = np.full(n, -1, dtype=int)
    if own_outcome and advanced:
        refresh_selection(np.arange(n), initial, 0)
        anchor = replay_batch(replay, selection_theta)[0]
        states, _, fallback = e194.apply_s3(replay, selection_theta, anchor, s3_plan, s3_rule)
        if fallback:
            initial_fallback = np.all(states == anchor, axis=1)
        states = states.astype(np.float32)
        valid = np.isfinite(states).all(axis=1) & (states[:, 0] > 0.) & (states >= 0.).all(axis=1)
        fail[~valid] = -2
    else:
        initialized = initialize_state(torch.from_numpy(replay[:, :, 0].copy()),
                                       torch.from_numpy(replay[:, :-1, 1:].copy()), torch.from_numpy(theta))
        states = initialized.state.numpy().copy()
        if not bool(initialized.validity.valid_mask.all()):
            raise ValueError("Original initial state failed")
    initial_states = states.copy()
    initial_parameters = (selection_theta if own_outcome and advanced else theta).copy()
    refresh_count = np.zeros(n,dtype=np.int16)
    failing_substep = np.zeros(n,dtype=np.int8)
    glucose = np.full((n, 288), np.nan, np.float32)
    delivered = np.zeros((n, 288), np.float32)
    egp = np.zeros((n, 288), bool)
    counters = {key: np.zeros(n, dtype=int) for key in ("evaluations", "numerical_rejections", "hard_min_rejections", "no_feasible", "upper_boundary", "filter_fallbacks", "correction_changes_selection", "candidate_negative_egp_steps", "candidate_valid_steps")}
    high_run = np.zeros(n, dtype=int)
    for k in range(289):
        high_run = np.where(previous[:, k, 0] >= policy.trigger.high_glucose_threshold_mg_dl, high_run+1, 0)
    last_high = np.full(n, -10000, dtype=int)
    # Aggregate outstanding meal mass is independent of selected insulin dose.
    outstanding = historical_outstanding(np.concatenate((previous[:, :288, 3], events[:, :, 2]), axis=1),
                                         np.concatenate((previous[:, :288, 4], events[:, :, 3]), axis=1))[:, 288:]
    fractions = np.array(policy.consumption.interval_fractions, np.float32)
    for step in range(288):
        j = 288+step
        active = np.flatnonzero(fail == -1)
        if not len(active):
            break
        h = history[active, j-288:j+1]
        history[active, j, 1] = events[active, step, 0]
        history[active, j, 2] = 0.
        history[active, j, 3] = events[active, step, 2]
        history[active, j, 4] = events[active, step, 3]
        if step % 24 == 0:
            h = history[active, j-288:j+1]
            if step:
                theta[active] = infer(base_model, h)
                refresh_count[active] += 1
            if advanced and (step or not own_outcome):
                refresh_selection(active, h, step)
        action = np.zeros(n, dtype=np.float32)
        if recorded_arm:
            action[active] = events[active, step, 1]
        else:
            high = (high_run >= (policy.trigger.high_glucose_persistence_minutes//5+1)) & (step-last_high >= policy.trigger.high_glucose_reassessment_minutes//5)
            triggered = active[high[active] | (events[active, step, 2] > 0.)]
            last_high[triggered[high[triggered]]] = step
            if len(triggered):
                counters["evaluations"][triggered] += 1
                if not advanced:
                    candidate_states, candidate_theta = states[triggered], theta[triggered]
                else:
                    # The candidate twin estimates hidden state from the
                    # arm's completed observations; that replay never
                    # mutates the continuing outcome state or parameters.
                    ch = history[triggered, j-288:j+1]
                    rep = replay_inputs(ch)
                    candidate_theta = selection_theta[triggered]
                    raw_anchor = replay_batch(rep, candidate_theta)[0]
                    candidate_states, _, fallback = e194.apply_s3(rep, candidate_theta, raw_anchor, s3_plan, s3_rule)
                    if fallback:
                        # The locked filter's fallback is the original aligned replay.
                        counters["filter_fallbacks"][triggered] += np.all(candidate_states == raw_anchor, axis=1)
                    candidate_states = candidate_states.astype(np.float32)
                paths, neg = candidate_paths(candidate_states, candidate_theta, events[triggered, step, 0],
                                             outstanding[triggered, step], doses, fractions)
                raw_result = select(paths, policy.scoring, doses)
                if advanced:
                    initial = paths[:, :, :24].copy()
                    # Apply the frozen R4 trend-specific residual and G5
                    # gates from completed recorded evidence, using each
                    # counterfactual candidate's origin-known proxy only.
                    gtheta=gastric_theta[triggered]
                    gastric_anchor=replay_batch(rep,gtheta)[0].astype(np.float32)
                    proxy,_=candidate_paths(gastric_anchor,gtheta,events[triggered,step,0],outstanding[triggered,step],doses,fractions,24)
                    offset=gated_offsets(evidence,triggered,ch,proxy,gateplan,residualplan)
                    corrected = initial + offset
                    paths[:, :, :24] = np.where(corrected > 0, corrected, initial)
                    if use_r6:
                        # R6 needs a complete positive 120-minute proxy. Work
                        # only on candidate paths with a valid first horizon.
                        m, k = paths.shape[:2]
                        flat = paths[:, :, :24].reshape(-1, 24)
                        valid = np.isfinite(flat).all(axis=1) & (flat > 0.).all(axis=1)
                        if valid.any():
                            hist = historical_indicators(history[triggered, j-288:j+1, :4])
                            historic = np.repeat(hist, k, axis=0)[valid]
                            current = np.repeat(history[triggered, j, 0], k)[valid]
                            basis = rapid.signals(historic, current, flat[valid])
                            corrected = rapid.apply_rule(r6_rule, basis, flat[valid], current)
                            flat[valid] = corrected
                            paths[:, :, :24] = flat.reshape(m,k,24)
                chosen, feasible, numerical, hard, selected_index = select(paths, policy.scoring, doses)
                action[triggered] = chosen
                counters["correction_changes_selection"][triggered] += chosen != raw_result[0]
                counters["numerical_rejections"][triggered] += numerical
                counters["hard_min_rejections"][triggered] += hard
                counters["no_feasible"][triggered] += ~feasible
                counters["upper_boundary"][triggered] += feasible & (chosen == doses[-1])
                counters["candidate_negative_egp_steps"][triggered] += neg.sum(axis=1)
                counters["candidate_valid_steps"][triggered] += np.isfinite(paths).sum(axis=(1,2))
        inputs = np.column_stack((events[active, step, 0], action[active], events[active, step, 3]))
        outcome_theta = selection_theta if own_outcome and advanced else theta
        updated, failed = advance_many(states[active], outcome_theta[active], inputs)
        bad = active[failed > 0]
        fail[bad] = step
        failing_substep[bad] = failed[failed > 0]
        good = active[failed == 0]
        states[good] = updated[failed == 0]
        history[good, j, 2] = action[good]
        current = states[good, 0] / np.float32(11.2) * np.float32(18.01559)
        history[good, j+1, 0] = current
        glucose[good, step] = current
        delivered[good, step] = action[good]
        egp[good, step] = states[good, 7] > 1.
        high_run[good] = np.where(current >= policy.trigger.high_glucose_threshold_mg_dl, high_run[good]+1, 0)
        if (step+1)%48 == 0:
            print(f"{name}: {step+1}/288, failures={int((fail!=-1).sum())}, elapsed={perf_counter()-start:.1f}s", flush=True)
    np.savez(work / f"{name}.npz", glucose=glucose, deliveries=delivered, negative=egp, fail=fail,
             initial_states=initial_states, initial_parameters=initial_parameters,
             initial_filter_fallback=initial_fallback, refresh_count=refresh_count,
             failing_substep=failing_substep, episode_ids=records.episode_id.to_numpy(str), **counters)
    values = metrics(records, glucose, delivered, egp, fail, counters, name)
    values.to_csv(work / f"{name}_episodes.csv", index=False)
    print(name, values[list(METRICS)].mean().to_dict(), flush=True)


def summarize(records, names=NAMES):
    # Use only complete episodes shared across every arm/seed and the historical paired population.
    available = [name for name in names if (WORK/f"{name}_episodes.csv").exists()]
    if tuple(available) != tuple(names):
        raise ValueError("Requested model run is incomplete")
    tables = {name: pd.read_csv(WORK/f"{name}_episodes.csv") for name in available}
    ids = set(pd.read_csv(WORK/"archive_reproduced.csv").episode_id)
    for table in tables.values():
        ids &= set(table.episode_id)
    pooled = pd.concat([table[table.episode_id.isin(ids)] for table in tables.values()], ignore_index=True)
    pooled.to_csv(RESULTS/"matched_episode_metrics.csv",index=False)
    measures = [*METRICS,"negative_egp_pct"]
    patient = pooled.groupby(["model", "patient_id", "split"])[measures].mean().reset_index()
    summary = patient.groupby("model")[measures].mean().assign(pairs=len(ids))
    pooled.groupby("model")[measures].mean().assign(pairs=len(ids)).to_csv(RESULTS/"pooled_summary.csv")
    summary.to_csv(RESULTS/"summary.csv")
    patient["pairs"] = patient.set_index(["model","patient_id","split"]).index.map(pooled.groupby(["model","patient_id","split"]).size())
    patient.to_csv(RESULTS/"per_patient.csv",index=False)
    failure_rows=[]
    attempted=[]
    for name in available:
        with np.load(WORK/f"{name}.npz") as data:
            f=data["fail"]
            fields=("evaluations", "numerical_rejections", "hard_min_rejections", "no_feasible", "upper_boundary", "filter_fallbacks", "correction_changes_selection", "candidate_negative_egp_steps", "candidate_valid_steps")
            attempted.append({"model":name,"attempted_episodes":len(f),"completed_episodes":int((f<0).sum()),**{key:int(data[key].sum()) for key in fields}})
            for ix in np.flatnonzero(f>=0):
                failure_rows.append({"model":name,"episode_id":records.iloc[ix].episode_id,"patient_id":records.iloc[ix].patient_id,"interval":int(f[ix])})
    pd.DataFrame(failure_rows,columns=["model","episode_id","patient_id","interval"]).to_csv(RESULTS/"failures.csv",index=False)
    pd.DataFrame(attempted).to_csv(RESULTS/"all_attempt_candidate_diagnostics.csv",index=False)
    print(summary.to_string(),flush=True)


def compare_baseline():
    archived = pd.read_csv(ARCHIVE / "per_episode_metrics.csv")
    rows=[]
    for model, arm in (("recorded", "recorded_bolus_baseline"), ("A0", "optimized_bolus")):
        actual=pd.read_csv(WORK/f"{model}_episodes.csv").set_index("episode_id")
        ref=archived[archived.arm.eq(arm)].set_index("episode_id")
        if not set(ref.index).issubset(actual.index):
            raise ValueError("Archived complete A0 episodes failed replay")
        actual=actual.loc[ref.index]
        diff=actual[list(METRICS)]-ref[list(METRICS)]
        for metric in METRICS:
            macro = diff.assign(patient_id=ref.patient_id).groupby("patient_id")[metric].mean().mean()
            rows.append({"model":model,"metric":metric,"max_abs_episode_delta":diff[metric].abs().max(),"mean_patient_delta":macro})
    table=pd.DataFrame(rows)
    table.to_csv(RESULTS/"baseline_replay_differences.csv",index=False)
    print(table.to_string(index=False),flush=True)
    if table.loc[table.metric.str.endswith("_pct"),"mean_patient_delta"].abs().max() > .005:
        raise ValueError("A0 replay did not reproduce the archive within 0.005 percentage points")
    # Verify the delivered action at every five-minute interval, including
    # the extra complete optimized arm from the historical failed pair.
    inventory=pd.read_csv(ARCHIVE/"episode_inventory.csv").query("eligible")
    ids=inventory.episode_id.to_numpy()
    inputs=pd.read_parquet(ARCHIVE/"full/applied_interval_inputs",columns=["episode_id","arm","interval_index","delivered_bolus_u"])
    raw=pd.read_parquet(ARCHIVE/"full/raw_glucose_trajectories",columns=["episode_id","arm","completed_episode_intervals","glucose_mg_dl"])
    interval_audit=[]
    for model,arm in (("recorded","recorded_bolus_baseline"),("A0","optimized_bolus")):
        with np.load(WORK/f"{model}.npz") as data:
            good=np.flatnonzero(data["fail"]<0)
            selected=ids[good]
            x=inputs[inputs.arm.eq(arm)&inputs.episode_id.isin(selected)].sort_values(["episode_id","interval_index"])
            y=raw[raw.arm.eq(arm)&raw.episode_id.isin(selected)&raw.completed_episode_intervals.gt(0)].sort_values(["episode_id","completed_episode_intervals"])
            np.testing.assert_array_equal(x.episode_id.to_numpy().reshape(-1,288)[:,0],selected)
            np.testing.assert_array_equal(y.episode_id.to_numpy().reshape(-1,288)[:,0],selected)
            np.testing.assert_array_equal(data["deliveries"][good].ravel(),x.delivered_bolus_u.to_numpy(np.float32))
            diff=np.abs(data["glucose"][good].ravel()-y.glucose_mg_dl.to_numpy())
            interval_audit.append({"model":model,"complete_episodes":len(good),"interval_dose_exact_match_float32":True,
                                   "glucose_max_abs_difference_mg_dl":float(diff.max()),"glucose_mean_abs_difference_mg_dl":float(diff.mean())})
    pd.DataFrame(interval_audit).to_csv(RESULTS/"baseline_interval_parity.csv",index=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=("baseline","research","summarize"),required=True)
    args=parser.parse_args()
    torch.set_num_threads(1)
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    final, records, previous, events = load_episodes()
    policy,doses=configuration()
    write_json(RESULTS/"effective_configuration.json", {"trigger":asdict(policy.trigger),"search":asdict(policy.search),"scoring":asdict(policy.scoring),"consumption":asdict(policy.consumption),"refresh":asdict(policy.refresh),"simulator":policy.source_payload["simulator"],"candidate_doses_u":doses.tolist(),"policy_sha256":policy.sha256,"phase28_candidate_readout":"apply frozen G5 and R6 only at 5–120 min; raw physical 125–240 min","outcome_evaluator":"A0, uncorrected, same initialization and scheduled GRU refresh per arm","prior_cutoff":"recorded history through each episode origin; no hypothetical outcomes"})
    base=build_model(final)
    if args.stage=="baseline":
        archive_reproduction(records)
        for name in ("recorded","A0"):
            run_arm(name,records,previous,events,base,base,policy,doses,None,None,None,None)
        summarize(records, ("recorded", "A0"))
        compare_baseline()
    elif args.stage=="research":
        assert (WORK/"A0_episodes.csv").exists()
        compare_baseline()
        frozen, lock, identity=verify_sources()
        phase24.verify_plan()
        phase11.checked_commit(phase24.LOCK)
        r6_lock=read_json(phase24.LOCK)
        assert all(sha256(phase24.RESULTS/f"{name}.csv")==digest for name,digest in r6_lock["evidence"].items())
        evidence=priors(records,frozen)
        _,s3_plan,s3_rule,*_=frozen
        _,_,gateplan,residualplan,*_=frozen[4]
        for name in NAMES[2:]:
            model=base if name=="S3" else e21.load_model(SimpleNamespace(data=SimpleNamespace(final=final)),"F5",int(name.rsplit("-",1)[1]),lock["checkpoints"][f"F5/{name.rsplit('-',1)[1]}"])
            run_arm(name,records,previous,events,base,model,policy,doses,evidence,s3_plan,s3_rule,r6_lock["rules"]["P24-R6"],gateplan,residualplan)
        summarize(records)
        write_json(RESULTS/"provenance.json",{**identity,"dataset_sha256":sha256(DATASET),"r6_lock_sha256":sha256(phase24.LOCK),"r6_rule":r6_lock["rules"]["P24-R6"],"population":len(records),"common_evaluator":"A0", "historical_only_priors":True,"bolus_policy_sha256":policy.sha256})
    else:
        summarize(records)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
