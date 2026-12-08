import numpy as np
import pandas as pd

from forecast import HORIZON, SIGNALS, WINDOW, sequences


def test_forecast_origin_precedes_target():
    ticks = np.arange(40)
    frame = pd.DataFrame({col: ticks for col in SIGNALS})
    frame["attack"] = ticks
    x, y = sequences(frame)
    assert x.shape == (40 - WINDOW - HORIZON + 1, WINDOW, len(SIGNALS))
    np.testing.assert_array_equal(x[:, -1, 0] + HORIZON, y)
    original = x.copy()
    frame["attack"] = -1
    np.testing.assert_array_equal(sequences(frame)[0], original)


def test_replay_predicts_after_warmup():
    from replay import events

    stream = events()
    try:
        batch = [next(stream) for _ in range(WINDOW + 1)]
    finally:
        stream.close()
    assert all(b["risk"] is None for b in batch[: WINDOW - 1])
    for b in batch[WINDOW - 1 :]:
        assert 0 <= b["risk"] <= 1
        assert sum(b["classes"].values()) == b["flows"]
        assert pd.Timestamp(b["target"]) - pd.Timestamp(b["time"]) == pd.Timedelta(
            minutes=HORIZON
        )
