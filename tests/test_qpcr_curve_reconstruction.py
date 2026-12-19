import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from train_qpcr_curve_models import reconstruct_curves

def test_reconstructs_two_wells_with_40_cycles():
    raw=pd.DataFrame({"cycle":range(1,41),"card":[1]*40,"dye":["fam"]*40,
      "A1":np.arange(10,50,dtype=float),"A2":np.arange(20,60,dtype=float)})
    result=reconstruct_curves(raw)
    assert result.shape==(2,43)
    a1=result.loc[result.position=="A1",[f"Cyc{i}" for i in range(1,41)]].to_numpy()
    assert np.isclose(a1.min(),1.0) and np.isclose(a1.max(),40.0)

def test_card_and_dye_keys_are_preserved():
    raw=pd.concat([
      pd.DataFrame({"cycle":range(1,41),"card":[1]*40,"dye":["fam"]*40,"A1":np.arange(40)}),
      pd.DataFrame({"cycle":range(1,41),"card":[2]*40,"dye":["vic"]*40,"A1":np.arange(40)+5})
    ],ignore_index=True)
    result=reconstruct_curves(raw)
    assert set(zip(result.card,result.dye))=={(1,"fam"),(2,"vic")}
