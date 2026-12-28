"""Record the actual selected checkpoint architecture and active pipeline locks."""
from __future__ import annotations

import torch

import train_phase21 as phase21
from common import BASELINE,ROOT,optimize,read_json,sha256,write_json
from phase29_selection import OUT,SEED,verify_lock


def main():
    lock,_=verify_lock()
    a0=torch.load(BASELINE,map_location="cpu",weights_only=True)
    f5_path=phase21.checkpoint("full","F5",SEED)
    f5=torch.load(f5_path,map_location="cpu",weights_only=True)
    assert sha256(BASELINE)==lock["a0_checkpoint_sha256"] and sha256(f5_path)==lock["f5_checkpoint_sha256"]
    factory=f5["training_protocol"]["model_factory"]
    assert factory["recipe"]=={"extras":["iob","cob"],"physiology_loss":True}
    assert tuple(a0["state_dict"]["gru.weight_ih_l0"].shape)==(192,4)
    assert tuple(f5["state_dict"]["core.gru.weight_ih_l0"].shape)==(192,8)
    assert a0["config"]["recent_raw"] is False
    assert "core.gru.weight_ih_l1" in f5["state_dict"] and "core.gru.weight_ih_l2" not in f5["state_dict"]
    write_json(OUT/"architecture_audit.json",{
        "a0_sha256":lock["a0_checkpoint_sha256"],"f5_seed123_sha256":lock["f5_checkpoint_sha256"],
        "a0_config":a0["config"],"f5_recipe":factory["recipe"],"f5_initialization":factory["initialization"],
        "f5_fixed_epochs":f5["training_protocol"]["fixed_epochs"],"f5_objective":f5["training_protocol"]["objective"],
        "f5_physiology_loss":read_json(ROOT/"phase21_plan.json")["physiology_loss"],
        "a0_input_channels":4,"f5_input_channels":8,"hidden_size":64,"gru_layers":2,"dropout":0.1,
        "parameter_names":optimize.PARAM_NAMES,"lower_bounds":optimize.LOWER,"upper_bounds":optimize.UPPER,
        "gastric_g2":read_json(ROOT/"phase9/locked_selection.json")["rules"]["G2"],
        "carbohydrate_c4":read_json(ROOT/"phase19_2/validation_lock.json")["settings"]["C4"],
        "s3_rule":read_json(ROOT/"phase19_3/validation_lock.json")["rules"]["S3"],
        "r4_rule":read_json(ROOT/"phase14/locked_validation_selection.json")["rules"]["R4"],
        "r4_recipe":read_json(ROOT/"phase14_plan.json")["recipes"]["short"],
        "g5_rule":read_json(ROOT/"phase15/locked_validation_selection.json")["rules"]["P15-G5"],
        "r6_rule":read_json(ROOT/"phase24/validation_lock.json")["rules"]["P24-R6"]})


if __name__=="__main__":
    main()
