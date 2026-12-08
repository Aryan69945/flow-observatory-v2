from collections import deque

import numpy as np
import torch
from torch import nn

WINDOW = 10
HORIZON = 5
SIGNALS = [
    "Flows",
    "Forward packets",
    "Return packets",
    "Forward bytes",
    "Return bytes",
    "SYN flags",
    "ACK flags",
    "Mean duration",
]


class TemporalModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(len(SIGNALS), 24, batch_first=True)
        self.head = nn.Linear(24, 1)

    def forward(self, x):
        outputs, _ = self.lstm(x)
        return self.head(outputs[:, -1]).flatten()


def sequences(frame):
    values = frame[SIGNALS].to_numpy(dtype=np.float32)
    labels = frame["attack"].to_numpy()
    return (
        np.stack(
            [
                values[i - WINDOW + 1 : i + 1]
                for i in range(WINDOW - 1, len(frame) - HORIZON)
            ]
        ),
        labels[WINDOW - 1 + HORIZON :],
    )


def scale(x, scaler):
    return (
        scaler.transform(np.log1p(x).reshape(-1, len(SIGNALS)))
        .reshape(x.shape)
        .astype("float32")
    )


def predict(model, x):
    if isinstance(model, TemporalModel):
        with torch.no_grad():
            return (
                model(torch.from_numpy(x).to(next(model.parameters()).device))
                .sigmoid()
                .cpu()
                .numpy()
            )
    return model.predict_proba(x.reshape(len(x), -1))[:, 1]
