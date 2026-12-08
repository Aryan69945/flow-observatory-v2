"""Time-window integrity, rollout and explanation checks for bank network forecasting."""

import numpy as np
import torch

from banking.network_capture import MinuteHistory
from banking.network_world import GROUPS, Predictor, World
from banking.train_network import samples
import pandas as pd
from banking.network_world import SIGNALS


def test_partial_and_interrupted_capture():
    class Model:
        def forecast(self, history):
            assert len(history) == 10
            return [sum(row[0] for row in history)]

    history = MinuteHistory(10)
    history.add(30, [1, 1, 1, 50, 50, 2])
    history.add(65, [1, 2, 1, 50, 50, 6])
    history.add(66, [1, 1, 3, 40, 80, 4])
    for minute in range(2, 11):
        history.advance(minute * 60, Model())
        assert not history.outlook
    history.advance(660, Model())
    assert history.outlook == [2]
    assert history.states[0] == [2, 3, 4, 90, 130, 5]
    history.advance(840, Model())
    assert not history.states and not history.outlook


def test_future_rows_are_only_targets():
    day = pd.DataFrame(
        np.arange(16 * 6, dtype="float32").reshape(16, 6), columns=SIGNALS
    )
    day["state"] = 0
    a, _, _, _ = samples([day])
    day.loc[10:, "Flows"] = 999
    day.loc[10:, "state"] = 1
    b, y, labels, _ = samples([day])
    np.testing.assert_array_equal(a[0], b[0])
    assert (y[0, :, 0] == 999).all() and labels[0].all()


def test_recursive_rollout_and_exact_group_attributions():
    model = World().eval()
    x = torch.randn(2, 10, 6)
    with torch.no_grad():
        _, before = model(x)
        model.next_state.bias.add_(3)
        _, after = model(x)
    torch.testing.assert_close(before[:, 0], after[:, 0])
    assert not torch.allclose(before[:, 1:], after[:, 1:])
    # Exercise the inference path without the deployment checkpoint.
    p = Predictor.__new__(Predictor)
    p.net = model
    p.center = torch.ones(6)
    p.scale = torch.ones(6)
    forecasts = p.forecast(np.arange(60).reshape(10, 6).tolist())
    assert len(forecasts) == 5
    for f in forecasts:
        assert set(f["contributions"]) == set(GROUPS)
        assert abs(sum(f["contributions"].values()) + f["baseline"] - f["score"]) < 1e-5
