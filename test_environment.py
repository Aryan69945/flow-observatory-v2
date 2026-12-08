import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import shap
import torch
import xgboost as xgb
from scapy.layers.l2 import Ether
from scapy.utils import rdpcap, wrpcap
from sklearn.tree import DecisionTreeClassifier


def test_tabular_ml():
    x = np.array([[0], [1], [2], [3]], dtype=np.float32)
    y = np.array([0, 0, 1, 1])
    table = pa.Table.from_pandas(pd.DataFrame(x, columns=["value"]))
    assert duckdb.from_arrow(table).count("*").fetchone() == (4,)
    tree = DecisionTreeClassifier(random_state=1).fit(x, y)
    assert np.array_equal(tree.predict(x), y)
    assert shap.TreeExplainer(tree)(x).values.shape[0] == len(y)
    assert xgb.XGBClassifier(n_estimators=2, n_jobs=1).fit(x, y).predict(x).shape == y.shape


def test_torch():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    a = torch.tensor([[2.0]], device=device)
    assert (a @ a).item() == 4
    print(torch.__version__, device, torch.cuda.get_device_name() if device == "cuda" else "")


def test_offline_pcap(tmp_path):
    path = str(tmp_path / "example.pcap")
    frame = Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02") / b"sample"
    wrpcap(path, [frame])
    assert bytes(rdpcap(path)[0]) == bytes(frame)
