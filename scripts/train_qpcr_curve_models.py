#!/usr/bin/env python3
"""Research-only qPCR curve classifier and Ct regressor; no clinical use."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import platform
import warnings
import zipfile
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score,
 confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, precision_score,
 recall_score, r2_score, roc_auc_score)
from xgboost import XGBClassifier, XGBRegressor

CYCLES=[f"Cyc{i}" for i in range(1,41)]
def reconstruct_curves(raw):
    positions=[c for c in raw.columns if c not in {"cycle","card","dye"}]
    rows=[]
    for (card,dye),g in raw.groupby(["card","dye"],sort=False):
        g=g.sort_values("cycle")
        if len(g)!=40: raise ValueError(f"Expected 40 cycles for {card}/{dye}")
        v=g[positions].to_numpy(dtype=np.float32).T
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",RuntimeWarning)
            mn=np.nanmin(v,axis=1,keepdims=True)
        v=v-mn+1.0
        f=pd.DataFrame(v,columns=CYCLES)
        f["card"],f["dye"],f["position"]=card,dye,positions
        rows.append(f)
    return pd.concat(rows,ignore_index=True)

def cls_metrics(y,p):
    yh=(p>=.5).astype(int); tn,fp,fn,tp=confusion_matrix(y,yh,labels=[0,1]).ravel()
    return {"accuracy":float(accuracy_score(y,yh)),"balanced_accuracy":float(balanced_accuracy_score(y,yh)),
     "precision":float(precision_score(y,yh,zero_division=0)),"sensitivity":float(recall_score(y,yh)),
     "specificity":float(tn/(tn+fp)),"f1":float(f1_score(y,yh)),
     "roc_auc":float(roc_auc_score(y,p)),"pr_auc":float(average_precision_score(y,p)),
     "tn":int(tn),"fp":int(fp),"fn":int(fn),"tp":int(tp)}

def run(archive_path,output):
    output.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive_path) as z:
        def read(name):
            member=next(n for n in z.namelist() if Path(n).name==name)
            b=z.read(member); return pd.read_csv(io.BytesIO(b)),hashlib.sha256(b).hexdigest()
        raw,rh=read("raw_training.csv"); labels,lh=read("qpcr_training_data.csv")
        niger,nh=read("niger_final.csv")
    archive_hash=hashlib.sha256(archive_path.read_bytes()).hexdigest()
    data=labels.merge(reconstruct_curves(raw),on=["card","dye","position"],how="left",validate="one_to_one")
    data=data.dropna(subset=["truth"]).copy()
    if data[CYCLES].isna().any().any(): raise ValueError("Missing raw curve after join")
    X=data[CYCLES].to_numpy(np.float32); y=data.truth.astype(int).to_numpy(); groups=data.card.to_numpy()
    tr,te=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(X,y,groups))
    if set(groups[tr]) & set(groups[te]): raise AssertionError("Card leakage")
    clf=XGBClassifier(n_estimators=400,max_depth=6,learning_rate=.05,subsample=.8,colsample_bytree=.8,
      min_child_weight=2,reg_lambda=2,objective="binary:logistic",eval_metric="logloss",
      tree_method="hist",n_jobs=4,random_state=42)
    clf.fit(X[tr],y[tr],verbose=False); prob=clf.predict_proba(X[te])[:,1]
    ct=pd.to_numeric(data.ct,errors="coerce").to_numpy(np.float32)
    ptr=tr[y[tr]==1]; pte=te[y[te]==1]
    reg=XGBRegressor(n_estimators=500,max_depth=5,learning_rate=.03,subsample=.8,colsample_bytree=.8,
      min_child_weight=2,reg_lambda=2,objective="reg:squarederror",tree_method="hist",n_jobs=4,random_state=42)
    reg.fit(X[ptr],ct[ptr],verbose=False); cp=reg.predict(X[pte]); err=np.abs(ct[pte]-cp)
    hold=data.iloc[te][["card","dye","position","truth","ct"]].copy()
    hold["probability"]=prob; hold["predicted_truth"]=(prob>=.5).astype(int)
    hold["ct_prediction_if_positive"]=np.nan
    hold.iloc[np.where(y[te]==1)[0],hold.columns.get_loc("ct_prediction_if_positive")]=cp
    hold.to_csv(output/"holdout_predictions.csv",index=False)
    # Separate evaluation: niger_final.csv is not used for fitting.
    nv=niger.truth.notna(); nx=niger.loc[nv,CYCLES].to_numpy(np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",RuntimeWarning); nmin=np.nanmin(nx,axis=1,keepdims=True)
    nx=nx-nmin+1.0; ny=niger.loc[nv,"truth"].astype(int).to_numpy(); npb=clf.predict_proba(nx)[:,1]
    nct=pd.to_numeric(niger.loc[nv,"Ct"],errors="coerce").to_numpy(np.float32)
    ni=np.where(ny==1)[0]; ncp=reg.predict(nx[ni]); ne=np.abs(nct[ni]-ncp)
    metrics={"primary_grouped_holdout":{"n_total":len(y),"n_train":len(tr),"n_holdout":len(te),
      "train_cards":len(set(groups[tr])),"holdout_cards":len(set(groups[te])),
      "card_overlap":len(set(groups[tr])&set(groups[te])),"positive_holdout":int((y[te]==1).sum()),
      "negative_holdout":int((y[te]==0).sum()),**cls_metrics(y[te],prob)},
      "ct_regression_on_true_positive_holdout":{"n_train_positive":len(ptr),"n_holdout_positive":len(pte),
      "mae":float(mean_absolute_error(ct[pte],cp)),"rmse":float(mean_squared_error(ct[pte],cp)**.5),
      "r2":float(r2_score(ct[pte],cp)),"within_1_cycle":float(np.mean(err<=1)),"within_2_cycles":float(np.mean(err<=2))},
      "secondary_niger_dataset_not_used_for_fitting":{"n":len(ny),**cls_metrics(ny,npb),
      "ct_regression_on_true_positives":{"n_positive":len(ni),"mae":float(mean_absolute_error(nct[ni],ncp)),
      "rmse":float(mean_squared_error(nct[ni],ncp)**.5),"r2":float(r2_score(nct[ni],ncp)),
      "within_1_cycle":float(np.mean(ne<=1)),"within_2_cycles":float(np.mean(ne<=2))}},
      "software":{"python":platform.python_version(),"pandas":pd.__version__,"numpy":np.__version__,
      "scikit_learn":sklearn.__version__,"xgboost":xgboost.__version__,"joblib":joblib.__version__}}
    (output/"metrics.json").write_text(json.dumps(metrics,indent=2)+"\n")
    manifest={"archive_sha256":archive_hash,"raw_training_csv_sha256":rh,
      "qpcr_training_data_csv_sha256":lh,"niger_final_csv_sha256":nh,
      "split":"GroupShuffleSplit(test_size=0.20, random_state=42), grouped by card",
      "normalization":"curve - min(curve) + 1","warning":"Research-only; not clinically validated. Niger provenance independence not established."}
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    joblib.dump(clf,output/"truth_classifier.joblib"); joblib.dump(reg,output/"ct_regressor.joblib")
    print(json.dumps(metrics,indent=2))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("artifacts/qpcr_curves"))
    a=ap.parse_args(); run(a.archive,a.output)
