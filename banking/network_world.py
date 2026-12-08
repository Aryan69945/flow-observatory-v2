"""CICIDS2017 minute-state model for the Juniper Bank network demonstration."""

import json
from math import factorial
from pathlib import Path

import numpy as np
import torch
from torch import nn

DIRECTORY = Path("data/banking/network-world")
SIGNALS = [
    "Flows",
    "Forward packets",
    "Return packets",
    "Forward bytes",
    "Return bytes",
    "Mean duration",
]
GROUPS = {
    "Flow count": [0],
    "Packet counts": [1, 2],
    "Payload bytes": [3, 4],
    "Flow duration": [5],
}
STATES = ["Normal", "DoS", "Password guessing", "Other attack"]
TECHNIQUES = {"DoS": "T1499", "Password guessing": "T1110"}
WINDOW = 10
HORIZON = 5


class World(nn.Module):
    """Apply the same one-minute transition on observations and predicted states."""

    def __init__(self):
        super().__init__()
        self.cell = nn.LSTM(len(SIGNALS), 24, batch_first=True)
        self.next_state = nn.Linear(24, len(SIGNALS))
        self.category = nn.Linear(24, len(STATES))

    def forward(self, history):
        outputs, memory = self.cell(history)
        h = outputs[:, -1:]
        states, logits = [], []
        for step in range(HORIZON):
            state = self.next_state(h)
            states.append(state[:, 0])
            logits.append(self.category(h[:, 0]))
            if step + 1 < HORIZON:
                h, memory = self.cell(state, memory)
        return torch.stack(states, 1), torch.stack(logits, 1)


class Predictor:
    def __init__(self):
        checkpoint = torch.load(
            DIRECTORY / "world.pt", map_location="cpu", weights_only=True
        )
        self.net = World()
        self.net.load_state_dict(checkpoint["weights"])
        self.net.eval()
        self.center = checkpoint["center"]
        self.scale = checkpoint["scale"]
        self.report = json.loads((DIRECTORY / "report.json").read_text())

    @torch.inference_mode()
    def forecast(self, history):
        inputs = (
            torch.log1p(torch.tensor(history, dtype=torch.float32)) - self.center
        ) / self.scale
        groups = list(GROUPS.values())
        n = len(groups)
        # Exact grouped Shapley values relative to the training mean log-state.
        masked = inputs.repeat(2**n, 1, 1)
        for mask in range(2**n):
            for j, indices in enumerate(groups):
                if not mask & (1 << j):
                    masked[mask, :, indices] = 0
        _, logits = self.net(masked)
        probs = logits.softmax(-1).numpy()
        risk = 1 - probs[:, :, 0]
        result = []
        for k, value in enumerate(risk[-1]):
            contributions = {}
            for j, name in enumerate(GROUPS):
                total = 0.0
                for mask in range(2**n):
                    if mask & (1 << j):
                        continue
                    size = mask.bit_count()
                    total += (
                        factorial(size)
                        * factorial(n - size - 1)
                        / factorial(n)
                        * (risk[mask | (1 << j), k] - risk[mask, k])
                    )
                contributions[name] = float(total)
            category = STATES[int(probs[-1, k].argmax())]
            result.append(
                dict(
                    minute=k + 1,
                    score=float(value),
                    state=category,
                    technique=TECHNIQUES.get(category),
                    baseline=float(risk[0, k]),
                    contributions=contributions,
                )
            )
        return result
