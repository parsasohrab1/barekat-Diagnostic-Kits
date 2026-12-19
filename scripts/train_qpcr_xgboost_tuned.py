#!/usr/bin/env python3
"""Grouped-CV tuning and locked-holdout evaluation for qPCR XGBoost (research-only)."""
import argparse
import hashlib
import io
import json
import platform
import zipfile
import warnings
from datetime import datetime, timezone
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.model_selection import GroupShuffleSplit, GroupKFold
from sklearn.metrics import (roc_auc_score, average_precision_score, balanced_accuracy_score,
 confusion_matrix, accuracy_score, precision_score, recall_score, f1_score,
 mean_absolute_error, mean_squared_error, r2_score)
from xgboost import XGBClassifier, XGBRegressor

C=[f"Cyc{i}" for i in range(1,41)]
CC=[
 dict(n_estimators=400,max_depth=6,learning_rate=.05,min_child_weight=2,subsample=.8,colsample_bytree=.8,reg_lambda=2.),
 dict(n_estimators=600,max_depth=4,learning_rate=.04,min_child_weight=2,subsample=.85,colsample_bytree=.85,reg_lambda=3.),
 dict(n_estimators=500,max_depth=5,learning_rate=.04,min_child_weight=3,subsample=.8,colsample_bytree=.9,reg_lambda=3.)]
RC=[
 dict(n_estimators=500,max_depth=5,learning_rate=.03,min_child_weight=2,subsample=.8,colsample_bytree=.8,reg_lambda=2.),
 dict(n_estimators=700,max_depth=4,learning_rate=.025,min_child_weight=2,subsample=.85,colsample_bytree=.85,reg_lambda=3.),
 dict(n_estimators=600,max_depth=5,learning_rate=.025,min_child_weight=3,subsample=.8,colsample_bytree=.9,reg_lambda=3.)]

def read(zf,name):
    n=next(n for n in zf.namelist() if Path(n).name==name)
    return pd.read_csv(io.BytesIO(zf.read(n)))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("artifacts/qpcr_xgb_tuned"))
    a=ap.parse_args(); a.output.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(a.archive) as z:
        raw=read(z,"raw_training.csv"); labels=read(z,"qpcr_training_data.csv")
    wells=[c for c in raw.columns if c not in {"cycle","card","dye"}]; curves=[]
    for (card,dye),g in raw.groupby(["card","dye"],sort=False):
        g=g.sort_values("cycle")
        if len(g)!=40: raise ValueError(f"Expected 40 cycles: {card}/{dye}")
        v=g[wells].to_numpy(np.float32).T
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",RuntimeWarning)
            v=v-np.nanmin(v,axis=1,keepdims=True)+1
        q=pd.DataFrame(v,columns=C); q["card"]=card; q["dye"]=dye; q["position"]=wells
        curves.append(q)
    d=labels.merge(pd.concat(curves,ignore_index=True),on=["card","dye","position"],
                   validate="one_to_one",indicator=True)
    if not (d["_merge"]=="both").all(): raise ValueError("Unmatched labeled wells")
    d=d.drop(columns="_merge").dropna(subset=["truth"]).copy()
    X=d[C].to_numpy(np.float32); y=d.truth.astype(int).to_numpy(); groups=d.card.to_numpy()
    tr,te=next(GroupShuffleSplit(n_splits=1,test_size=.20,random_state=42).split(X,y,groups))
    if set(groups[tr]) & set(groups[te]): raise AssertionError("Card leakage")
    cv=GroupKFold(n_splits=3); Xtr,ytr,gtr=X[tr],y[tr],groups[tr]
    cc=[]
    for cfg in CC:
        fs=[]
        for i,j in cv.split(Xtr,ytr,gtr):
            m=XGBClassifier(**cfg,objective="binary:logistic",eval_metric="logloss",
                             tree_method="hist",n_jobs=4,random_state=42)
            m.fit(Xtr[i],ytr[i],verbose=False); p=m.predict_proba(Xtr[j])[:,1]
            fs.append(dict(roc_auc=float(roc_auc_score(ytr[j],p)),
              pr_auc=float(average_precision_score(ytr[j],p)),
              balanced_accuracy=float(balanced_accuracy_score(ytr[j],p>=.5))))
        cc.append(dict(config=cfg,folds=fs,
          mean_roc_auc=float(np.mean([f["roc_auc"] for f in fs])),
          mean_pr_auc=float(np.mean([f["pr_auc"] for f in fs])),
          mean_balanced_accuracy=float(np.mean([f["balanced_accuracy"] for f in fs]))))
    bestc=max(cc,key=lambda q:q["mean_balanced_accuracy"])["config"]
    oof=np.full(len(tr),np.nan)
    for i,j in cv.split(Xtr,ytr,gtr):
        m=XGBClassifier(**bestc,objective="binary:logistic",eval_metric="logloss",
                        tree_method="hist",n_jobs=4,random_state=42)
        m.fit(Xtr[i],ytr[i],verbose=False); oof[j]=m.predict_proba(Xtr[j])[:,1]
    threshold=max(np.linspace(.05,.95,181),
                  key=lambda t:balanced_accuracy_score(ytr,oof>=t))
    clf=XGBClassifier(**bestc,objective="binary:logistic",eval_metric="logloss",
                       tree_method="hist",n_jobs=4,random_state=42)
    clf.fit(X[tr],y[tr],verbose=False); p=clf.predict_proba(X[te])[:,1]
    def cm(t):
        pred=(p>=t).astype(int); tn,fp,fn,tp=confusion_matrix(y[te],pred,labels=[0,1]).ravel()
        return dict(threshold=float(t),accuracy=float(accuracy_score(y[te],pred)),
          balanced_accuracy=float(balanced_accuracy_score(y[te],pred)),
          precision=float(precision_score(y[te],pred,zero_division=0)),
          sensitivity=float(recall_score(y[te],pred)),specificity=float(tn/(tn+fp)),
          f1=float(f1_score(y[te],pred)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
    ct=pd.to_numeric(d.ct,errors="coerce").to_numpy(np.float32)
    pt=tr[y[tr]==1]; pe=te[y[te]==1]; Xp=X[pt]; yp=ct[pt]; gp=groups[pt]
    rc=[]
    for cfg in RC:
        fs=[]
        for i,j in cv.split(Xp,yp,gp):
            m=XGBRegressor(**cfg,objective="reg:squarederror",tree_method="hist",n_jobs=4,random_state=42)
            m.fit(Xp[i],yp[i],verbose=False); pred=m.predict(Xp[j])
            fs.append(dict(mae=float(mean_absolute_error(yp[j],pred)),
              rmse=float(mean_squared_error(yp[j],pred)**.5),r2=float(r2_score(yp[j],pred))))
        rc.append(dict(config=cfg,folds=fs,
          mean_mae=float(np.mean([f["mae"] for f in fs])),
          mean_rmse=float(np.mean([f["rmse"] for f in fs])),
          mean_r2=float(np.mean([f["r2"] for f in fs]))))
    bestr=min(rc,key=lambda q:q["mean_mae"])["config"]
    reg=XGBRegressor(**bestr,objective="reg:squarederror",tree_method="hist",n_jobs=4,random_state=42)
    reg.fit(X[pt],ct[pt],verbose=False); cp=reg.predict(X[pe]); e=np.abs(ct[pe]-cp)
    hold=d.iloc[te][["card","dye","position","truth","ct"]].copy()
    hold["probability"]=p; hold["prediction_threshold_0_5"]=(p>=.5).astype(int)
    hold["prediction_threshold_cv"]=(p>=threshold).astype(int)
    hold.to_csv(a.output/"holdout_predictions.csv",index=False)
    classifier_path=a.output/"truth_xgboost_tuned.joblib"
    regressor_path=a.output/"ct_xgboost_tuned.joblib"
    joblib.dump(clf,classifier_path,compress=3)
    joblib.dump(reg,regressor_path,compress=3)
    manifest=dict(
      generated_at=datetime.now(timezone.utc).isoformat(),
      source_archive=a.archive.name,
      source_archive_sha256=hashlib.sha256(a.archive.read_bytes()).hexdigest(),
      model_artifacts=dict(
        amplification_classifier=dict(
          file=classifier_path.name,
          sha256=hashlib.sha256(classifier_path.read_bytes()).hexdigest()),
        ct_regressor=dict(
          file=regressor_path.name,
          sha256=hashlib.sha256(regressor_path.read_bytes()).hexdigest())),
      features=C,
      normalization="curve - min(curve) + 1",
      preprocessing_version="qpcr-curve-min-shift-plus-one-v1",
      classifier_threshold_default=0.50,
      classifier_threshold_selected_on_training_oof=float(threshold),
      split="GroupShuffleSplit(test_size=0.20, random_state=42), grouped by card",
      training_validation="3-fold GroupKFold within training partition only",
      intended_use="research_only_amplification_curve_analysis",
      ct_estimate_status="exploratory_not_validated",
      ct_use_permitted=False,
      limitations=[
        "Amplification truth is not a disease diagnosis.",
        "The selected threshold is research-only, not a clinical cutoff.",
        "No independent laboratory, instrument, or clinical validation is established."
      ],
      environment=dict(
        python=platform.python_version(),
        numpy=np.__version__,
        pandas=pd.__version__,
        scikit_learn=sklearn.__version__,
        xgboost=xgboost.__version__))
    (a.output/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    result=dict(classifier=dict(holdout_threshold_0_5=cm(.5),
      holdout_threshold_selected_on_train_cv=cm(threshold),
      roc_auc=float(roc_auc_score(y[te],p)),pr_auc=float(average_precision_score(y[te],p))),
      ct_regression=dict(n_train_positive=int(len(pt)),n_holdout_positive=int(len(pe)),
      mae=float(mean_absolute_error(ct[pe],cp)),rmse=float(mean_squared_error(ct[pe],cp)**.5),
      r2=float(r2_score(ct[pe],cp)),within_1_cycle=float(np.mean(e<=1)),
      within_2_cycles=float(np.mean(e<=2))),
      data=dict(n_labeled_wells=int(len(d)),train_wells=int(len(tr)),holdout_wells=int(len(te)),
      train_cards=len(set(groups[tr])),holdout_cards=len(set(groups[te])),card_overlap=0),
      selected_parameters=dict(classifier=bestc,regressor=bestr),
      validation=dict(method="3-fold GroupKFold within training partition only",
      selected_threshold=float(threshold),threshold_objective="max balanced accuracy on training OOF predictions"),
      software=dict(python=__import__("platform").python_version(),numpy=np.__version__,
      pandas=pd.__version__,scikit_learn=sklearn.__version__,xgboost=xgboost.__version__),
      warning="Research-only; not clinically validated.")
    (a.output/"metrics.json").write_text(json.dumps(result,indent=2))
    (a.output/"cv_tuning_results.json").write_text(json.dumps(
      {"classifier_candidates":cc,"regressor_candidates":rc},indent=2))
    print(json.dumps(result,indent=2))
if __name__=="__main__": main()
