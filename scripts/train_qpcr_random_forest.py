#!/usr/bin/env python3
"""Train Random Forest qPCR truth and Ct models. Research use only."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import platform
import zipfile
import warnings
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score,
 confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, precision_score,
 recall_score, r2_score, roc_auc_score)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline

CYCLES=[f"Cyc{i}" for i in range(1,41)]
def read_member(z,name):
    member=next(n for n in z.namelist() if Path(n).name==name)
    content=z.read(member)
    return pd.read_csv(io.BytesIO(content)),hashlib.sha256(content).hexdigest()
def reconstruct(raw):
    positions=[c for c in raw.columns if c not in {"cycle","card","dye"}]
    rows=[]
    for (card,dye),group in raw.groupby(["card","dye"],sort=False):
        group=group.sort_values("cycle")
        if len(group)!=40: raise ValueError(f"Expected 40 cycles for {card}/{dye}")
        values=group[positions].to_numpy(np.float32).T
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",RuntimeWarning)
            minimum=np.nanmin(values,axis=1,keepdims=True)
        values=values-minimum+1.0
        frame=pd.DataFrame(values,columns=CYCLES)
        frame["card"],frame["dye"],frame["position"]=card,dye,positions
        rows.append(frame)
    return pd.concat(rows,ignore_index=True)
def metrics(y,prob):
    pred=(prob>=.5).astype(int)
    tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
    return {"accuracy":float(accuracy_score(y,pred)),"balanced_accuracy":float(balanced_accuracy_score(y,pred)),
      "precision":float(precision_score(y,pred,zero_division=0)),"sensitivity":float(recall_score(y,pred)),
      "specificity":float(tn/(tn+fp)),"f1":float(f1_score(y,pred)),
      "roc_auc":float(roc_auc_score(y,prob)),"pr_auc":float(average_precision_score(y,prob)),
      "tn":int(tn),"fp":int(fp),"fn":int(fn),"tp":int(tp)}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("artifacts/qpcr_random_forest"))
    args=ap.parse_args(); args.output.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.archive) as z:
        raw,rh=read_member(z,"raw_training.csv")
        labels,lh=read_member(z,"qpcr_training_data.csv")
        niger,nh=read_member(z,"niger_final.csv")
    data=labels.merge(reconstruct(raw),on=["card","dye","position"],how="left",validate="one_to_one")
    data=data.dropna(subset=["truth"])
    X=data[CYCLES].to_numpy(np.float32); y=data.truth.astype(int).to_numpy(); groups=data.card.to_numpy()
    train,test=next(GroupShuffleSplit(n_splits=1,test_size=.20,random_state=42).split(X,y,groups))
    if set(groups[train]) & set(groups[test]): raise AssertionError("Card leakage")
    classifier=make_pipeline(SimpleImputer(strategy="median"),
      RandomForestClassifier(n_estimators=500,max_features="sqrt",min_samples_leaf=1,
        class_weight="balanced_subsample",n_jobs=4,random_state=42))
    classifier.fit(X[train],y[train]); probability=classifier.predict_proba(X[test])[:,1]
    ct=pd.to_numeric(data.ct,errors="coerce").to_numpy(np.float32)
    train_pos=train[y[train]==1]; test_pos=test[y[test]==1]
    regressor=make_pipeline(SimpleImputer(strategy="median"),
      RandomForestRegressor(n_estimators=500,max_features=1.0,min_samples_leaf=1,n_jobs=4,random_state=42))
    regressor.fit(X[train_pos],ct[train_pos]); ct_pred=regressor.predict(X[test_pos])
    hold=data.iloc[test][["card","dye","position","truth","ct"]].copy()
    hold["probability"]=probability; hold["predicted_truth"]=(probability>=.5).astype(int)
    hold["ct_prediction_if_positive"]=np.nan
    hold.iloc[np.where(y[test]==1)[0],hold.columns.get_loc("ct_prediction_if_positive")]=ct_pred
    hold.to_csv(args.output/"holdout_predictions.csv",index=False)
    valid=niger.truth.notna(); NX=niger.loc[valid,CYCLES].to_numpy(np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",RuntimeWarning)
        NX=NX-np.nanmin(NX,axis=1,keepdims=True)+1.0
    ny=niger.loc[valid,"truth"].astype(int).to_numpy(); nprob=classifier.predict_proba(NX)[:,1]
    nct=pd.to_numeric(niger.loc[valid,"Ct"],errors="coerce").to_numpy(np.float32)
    npos=np.where(ny==1)[0]; ncp=regressor.predict(NX[npos])
    def regmetrics(actual,pred):
        error=np.abs(actual-pred)
        return {"n":int(len(actual)),"mae":float(mean_absolute_error(actual,pred)),
          "rmse":float(mean_squared_error(actual,pred)**.5),"r2":float(r2_score(actual,pred)),
          "within_1_cycle":float(np.mean(error<=1)),"within_2_cycles":float(np.mean(error<=2))}
    result={"algorithm":"Random Forest",
      "primary_card_grouped_holdout":{"n":len(y),"train_n":len(train),"holdout_n":len(test),
       "train_cards":len(set(groups[train])),"holdout_cards":len(set(groups[test])),
       "card_overlap":len(set(groups[train])&set(groups[test])),**metrics(y[test],probability)},
      "ct_regression_true_positive_holdout":regmetrics(ct[test_pos],ct_pred),
      "secondary_niger_not_used_for_fitting":{"n":len(ny),**metrics(ny,nprob),
       "ct_regression_true_positives":regmetrics(nct[npos],ncp)},
      "software":{"python":platform.python_version(),"pandas":pd.__version__,
       "numpy":np.__version__,"scikit_learn":sklearn.__version__,"joblib":joblib.__version__},
      "limitations":["Research-only; not clinically validated.",
       "Niger provenance and laboratory/instrument independence not established.",
       "No EQA raw fluorescence curves available for model validation."]}
    (args.output/"metrics.json").write_text(json.dumps(result,indent=2)+"\n")
    manifest={"archive_sha256":hashlib.sha256(args.archive.read_bytes()).hexdigest(),
      "raw_training_csv_sha256":rh,"qpcr_training_data_csv_sha256":lh,"niger_final_csv_sha256":nh,
      "split":"GroupShuffleSplit(test_size=0.20, random_state=42), grouped by card",
      "features":CYCLES,"algorithm":"RandomForestClassifier + RandomForestRegressor",
      "normalization":"curve - min(curve) + 1"}
    (args.output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    joblib.dump(classifier,args.output/"truth_random_forest.joblib")
    joblib.dump(regressor,args.output/"ct_random_forest.joblib")
    print(json.dumps(result,indent=2))
if __name__=="__main__": main()
