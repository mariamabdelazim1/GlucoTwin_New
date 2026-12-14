#!/usr/bin/env python3
from common import *
def main():
    loaded, frame, _ = load_contract(); _, records, table, stats, covariance = prepare_references(frame, loaded)
    train, val, patients = split_indices(records); info, matrix, eigval, eigvec, weights = weak_matrix(records.iloc[train].patient_id.unique())
    np.savez(RESULTS/"regularization_matrices.npz", information=info, weak_regularizer=matrix, eigenvalues=eigval, eigenvectors=eigvec, weights=weights)
    write_json(RESULTS/"reference_manifest.json",{"windows":len(table),"patients":table.patient_id.nunique(),"inner_validation_patients":patients,"training_windows":len(train),"selection_windows":len(val),"equal_windows_per_patient":True})
    print(stats.to_string(index=False))
if __name__=="__main__": main()
