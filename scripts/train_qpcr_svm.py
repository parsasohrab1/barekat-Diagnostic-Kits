#!/usr/bin/env python3
"""Train approximate RBF-SVM models for qPCR curves (research-only).

Uses the same card-grouped holdout as the XGBoost/RF benchmarks.
The RBF kernel is approximated with random Fourier features to make
training practical on the full training partition.
"""
from __future__ import annotations
import argparse
import io
import json
import zipfile
import warnings
import platform
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler
from sklearn.kernel_approximation import RBFSampler
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC, LinearSVR
from sklearn.metrics import (accuracy_score, balanced_accuracy_score,
    precision_score, recall_score, f1_score, roc_auc_score,
    average_precision_score, confusion_matrix, mean_absolute_error,
    mean_squared_error, r2_score)

CYCLES=[f"Cyc{i}" for i in range(1,41)]
def member(zf, filename):
    name=next(n for n in zf.namelist() if Path(n).name==filename)
    return pd.read_csv(io.BytesIO(zf.read(name)))

def reconstruct(raw):
    cols=[c for c in raw.columns if c not in {"cycle","card","dye"}]
    parts=[]
    for (card,dye),g in raw.groupby(["card","dye"],sort=False):
        g=g.sort_values("cycle")
        if len(g)!=40: raise ValueError(f"Expected 40 cycles: {card}/{dye}")
        values=g[cols].to_numpy(dtype=np.float32).T
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",RuntimeWarning)
            minimum=np.nanmin(values,axis=1,keepdims=True)
        values=values-minimum+1.0
        frame=pd.DataFrame(values,columns=CYCLES)
        frame["card"]=card; frame["dye"]=dye; frame["position"]=cols
        parts.append(frame)
    return pd.concat(parts,ignore_index=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("artifacts/qpcr_svm"))
    args=ap.parse_args(); args.output.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.archive) as zf:
        raw=member(zf,"raw_training.csv")
        labels=member(zf,"qpcr_training_data.csv")
    curves=reconstruct(raw)
    data=labels.merge(curves,on=["card","dye","position"],how="left",
                      validate="one_to_one",indicator=True)
    if not (data["_merge"]=="both").all(): raise ValueError("Missing raw curves")
    data=data.drop(columns="_merge").dropna(subset=["truth"]).copy()
    X=data[CYCLES].to_numpy(np.float32)
    y=data.truth.astype(int).to_numpy()
    groups=data.card.to_numpy()
    train_idx,test_idx=next(GroupShuffleSplit(n_splits=1,test_size=.20,
                                random_state=42).split(X,y,groups))
    if set(groups[train_idx]) & set(groups[test_idx]):
        raise AssertionError("Card leakage")
    clf=make_pipeline(StandardScaler(),
        RBFSampler(gamma=1/40,n_components=1024,random_state=42),
        LinearSVC(C=1.0,class_weight="balanced",dual="auto",
                  max_iter=6000,random_state=42))
    clf.fit(X[train_idx],y[train_idx])
    scores=clf.decision_function(X[test_idx])
    pred=(scores>=0).astype(int)
    tn,fp,fn,tp=confusion_matrix(y[test_idx],pred,labels=[0,1]).ravel()
    classification={
      "accuracy":float(accuracy_score(y[test_idx],pred)),
      "balanced_accuracy":float(balanced_accuracy_score(y[test_idx],pred)),
      "precision":float(precision_score(y[test_idx],pred,zero_division=0)),
      "sensitivity":float(recall_score(y[test_idx],pred)),
      "specificity":float(tn/(tn+fp)),
      "f1":float(f1_score(y[test_idx],pred)),
      "roc_auc":float(roc_auc_score(y[test_idx],scores)),
      "pr_auc":float(average_precision_score(y[test_idx],scores)),
      "tn":int(tn),"fp":int(fp),"fn":int(fn),"tp":int(tp)}
    ct=pd.to_numeric(data.ct,errors="coerce").to_numpy(np.float32)
    pos_train=train_idx[y[train_idx]==1]; pos_test=test_idx[y[test_idx]==1]
    if not np.isfinite(ct[pos_train]).all() or not np.isfinite(ct[pos_test]).all():
        raise ValueError("Positive Ct values must be finite")
    reg=make_pipeline(StandardScaler(),
        RBFSampler(gamma=1/40,n_components=1024,random_state=42),
        LinearSVR(C=1.0,epsilon=.1,max_iter=12000,random_state=42,dual="auto"))
    reg.fit(X[pos_train],ct[pos_train])
    ct_pred=reg.predict(X[pos_test]); errors=np.abs(ct[pos_test]-ct_pred)
    regression={"n_train_positive":int(len(pos_train)),
      "n_holdout_positive":int(len(pos_test)),
      "mae":float(mean_absolute_error(ct[pos_test],ct_pred)),
      "rmse":float(mean_squared_error(ct[pos_test],ct_pred)**.5),
      "r2":float(r2_score(ct[pos_test],ct_pred)),
      "within_1_cycle":float(np.mean(errors<=1)),
      "within_2_cycles":float(np.mean(errors<=2))}
    hold=data.iloc[test_idx][["card","dye","position","truth","ct"]].copy()
    hold["decision_score"]=scores; hold["predicted_truth"]=pred
    hold["classifier_correct"]=hold.truth.astype(int).to_numpy()==pred
    hold["ct_prediction_if_positive"]=np.nan
    hold.loc[hold.index[y[test_idx]==1],"ct_prediction_if_positive"]=ct_pred
    hold.to_csv(args.output/"holdout_predictions.csv",index=False)
    joblib.dump(clf,args.output/"truth_svm_rbf_approx.joblib",compress=3)
    joblib.dump(reg,args.output/"ct_svm_rbf_approx.joblib",compress=3)
    metrics={"algorithm":"Approximate RBF-SVM",
      "primary_grouped_holdout":{"n_total":int(len(data)),
      "n_train":int(len(train_idx)),"n_holdout":int(len(test_idx)),
      "train_cards":int(len(set(groups[train_idx]))),
      "holdout_cards":int(len(set(groups[test_idx]))),"card_overlap":0,
      **classification},
      "ct_regression_on_true_positive_holdout":regression,
      "configuration":{"kernel_approximation":"RBFSampler",
      "n_components":1024,"gamma":1/40,"random_state":42,
      "classifier":"LinearSVC(C=1.0,class_weight=balanced,max_iter=6000)",
      "regressor":"LinearSVR(C=1.0,epsilon=0.1,max_iter=12000)",
      "scaling":"StandardScaler"},
      "limitations":["Approximate RBF kernel, not exact kernel SVC.",
      "Decision scores are not calibrated probabilities.",
      "Research-only; not clinically validated."],
      "software":{"python":platform.python_version(),
      "scikit_learn":sklearn.__version__,"numpy":np.__version__,
      "pandas":pd.__version__}}
    (args.output/"metrics.json").write_text(json.dumps(metrics,indent=2),encoding="utf-8")
    manifest={"source_archive":args.archive.name,
      "split":"GroupShuffleSplit(test_size=0.20, random_state=42), grouped by card",
      "normalization":"curve - min(curve) + 1","features":CYCLES,
      "classification_target":"truth","regression_target":"ct for truth==1 only",
      "kernel":"RBF approximated by 1024 random Fourier features",
      "random_state":42,"card_overlap":0,
      "warning":"Research-only. Not clinically validated."}
    (args.output/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(json.dumps(metrics,indent=2))
if __name__=="__main__": main()
