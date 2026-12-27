from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from phase27_forecasts import reconstruct
from run_phase27 import MEASURES,archive_match,incremental_r6,rank_scores,winners,with_precision


def test_precision_uses_existing_strict_event_counts():
    row={"n":100,"low_n":10,"missed_low_count":4,"false_low_count":3,
         "high_n":20,"missed_high_count":5,"false_high_count":10}
    derived=with_precision(row)
    assert derived["low_tp"]==6 and derived["high_tp"]==15
    assert derived["low_tn"]==87 and derived["high_tn"]==70
    assert derived["low_precision"]==pytest.approx(6/9)
    assert derived["high_precision"]==pytest.approx(15/25)


def test_winner_uses_accuracy_and_reports_separate_mae_winners():
    rows=[]
    for name,acc,mae in [("A0",.7,15.),("S3",.8,17.),("H2",.8,16.)]:
        for split in ("validation","testing"):
            for mode in ("known_inputs","deployment_no_new_events"):
                for h in (30,60,120):
                    row={key:0. for key in MEASURES}
                    row.update({"experiment":name,"split":split,"scenario":mode,"patient_id":"all",
                                "scope":"endpoint","horizon_min":h,"seed":42,"threshold_accuracy":acc,
                                "mae":mae,"low_threshold_accuracy":acc,"low_mae":mae,
                                "normal_threshold_accuracy":acc,"normal_mae":mae,
                                "high_threshold_accuracy":acc,"high_mae":mae})
                    rows.append(row)
    result=winners(pd.DataFrame(rows))
    overall=result.query("split=='both' and scenario=='both' and horizon_min==60 and range=='overall'").iloc[0]
    assert overall.accuracy_winner=="H2"
    assert set(overall.accuracy_ties.split(" / "))=={"H2","S3"}
    assert overall.mae_winner=="A0"


def test_ranking_preserves_eligibility_and_complementary_r6_check():
    rows=[]
    for name,score,eligible in [("F5+S3",80.,True),("P24-R6",80.2,True),("S3",81.,False)]:
        for seed in (42,123,2026):
            rows.append({"experiment":name,"seed":seed,"scenario":"known_inputs","score":score,
                         "weighted_balanced_accuracy":score,"weighted_overall_accuracy":score,
                         "weighted_event_f1":score,"weighted_mae":15.,"eligible":eligible,
                         "negative_egp_delta_pp":0.})
    ranked=rank_scores(pd.DataFrame(rows))
    assert ranked.iloc[0].experiment=="S3" and not ranked.iloc[0].eligible
    metric=[]
    for name in ("F5+S3","P24-R6"):
        metric.append({"experiment":name,"split":"validation","scenario":"known_inputs","seed":42,
                       "patient_id":"all","scope":"endpoint","horizon_min":60,"low_threshold_accuracy":.75,
                       "normal_threshold_accuracy":.8,"high_threshold_accuracy":.6,
                       "threshold_accuracy":.78,"mae":15.,"low_recall":.6,"high_recall":.6,
                       "low_false_positive_rate":.01 if name=="F5+S3" else .02,"high_false_positive_rate":.02})
    result=incremental_r6(pd.DataFrame(metric),ranked)
    assert not result["justified"] and not result["false_low_rate_preserved"]
    metric[1]["low_false_positive_rate"]=.01
    assert incremental_r6(pd.DataFrame(metric),ranked)["justified"]


def test_reject_unlocked_cohort():
    with pytest.raises(ValueError):
        reconstruct("development")
