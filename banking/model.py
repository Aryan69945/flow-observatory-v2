"""Frozen request encoder, normal-request distance, and compact forecasting heads."""

import json
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import torch
from torch import nn
from transformers import BertModel, BertTokenizerFast

HOME = Path("data/banking")
NAMES = [
    "denied",
    "failed",
    "own account",
    "other account",
    "transfer",
    "ledger",
    "large amount",
    "log body bytes",
    "query fields",
    "extra fields",
    "seconds since previous",
    "request anomaly",
]
torch.set_num_threads(2)


class Encoder:
    def __init__(self):
        path = HOME / "encoder"
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.bf16 = self.device == "cuda" and torch.cuda.is_bf16_supported()
        self.model = (
            BertModel.from_pretrained(path, local_files_only=True)
            .to(self.device)
            .eval()
        )
        self.tokens = BertTokenizerFast.from_pretrained(path, local_files_only=True)
        if self.bf16:
            self.model.to(torch.bfloat16)

    @lru_cache(maxsize=4096)
    @torch.inference_mode()
    def vector(self, serialized):
        inputs = self.tokens(
            serialized,
            return_tensors="pt",
            max_length=256,
            truncation=True,
            return_overflowing_tokens=True,
            padding=True,
        )
        inputs.pop("overflow_to_sample_mapping", None)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        h = self.model(**inputs).last_hidden_state.float()
        mask = inputs["attention_mask"].unsqueeze(-1)
        return ((h * mask).sum((0, 1)) / mask.sum()).cpu().numpy()


def representation(encoder, doc):
    return encoder.vector(json.dumps(doc, sort_keys=True, separators=(",", ":")))


def features(doc, status, delta, vec, center, scale):
    anomaly = float(np.sqrt(np.mean(((vec - center) / scale) ** 2)))
    return [
        status == 403,
        status >= 400,
        doc["owner"] == "self",
        doc["owner"] == "other",
        doc["route"] == "/v1/transfers",
        doc["route"] == "/v1/ledger",
        doc["amount"] == "large",
        np.log1p(doc["body_bytes"]),
        doc["query_fields"],
        doc["extra_fields"],
        min(600, max(0, delta)) / 60,
        anomaly,
    ]


def window(history, now):
    recent = [v for t, v in history if 0 <= now - t <= 600][-32:]
    out = np.zeros((32, len(NAMES) + 1), dtype=np.float32)
    for i, v in enumerate(recent, start=32 - len(recent)):
        out[i] = [*v, 1]
    return out


def flat(x):
    return np.concatenate(
        [
            x[:, -1, :-1],
            x[:, -3:, :-1].mean(1),
            x[:, :, :-1].sum(1) / np.maximum(1, x[:, :, -1:].sum(1)),
        ],
        axis=1,
    )


class Temporal(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(len(NAMES) + 1, 32, batch_first=True)
        self.head = nn.Linear(32, 6)

    def forward(self, x):
        seq, _ = self.lstm(x)
        return self.head(seq[:, -1])


class Runtime:
    def __init__(self):
        self.encoder = Encoder()
        self.bundle = joblib.load(HOME / "heads.joblib")
        self.net = Temporal()
        self.net.load_state_dict(
            torch.load(HOME / "temporal.pt", map_location="cpu", weights_only=True)
        )
        self.net.eval()

    def measure(self, doc, status, gap):
        b = self.bundle
        return features(
            doc, status, gap, representation(self.encoder, doc), b["center"], b["scale"]
        )

    @torch.inference_mode()
    def scores(self, x):
        seq = self.net(torch.from_numpy(x)).sigmoid().numpy()
        a = flat(x)
        for k, name in enumerate(self.bundle["selected"]):
            if name == "logistic":
                seq[:, k] = self.bundle["lr"][k].predict_proba(a)[:, 1]
            elif name == "structured":
                seq[:, k] = self.bundle["structured"][k].predict_proba(
                    np.delete(a, [11, 23, 35], axis=1)
                )[:, 1]
        return seq
