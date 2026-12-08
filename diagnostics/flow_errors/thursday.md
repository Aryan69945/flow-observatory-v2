## Thursday results

458,810 flows. Binary counts are TN 455,258, FP 1,336, FN 2,024, TP 192. Exact category accuracy is 99.23%. Binary recall is 8.66%.

### Per-class metrics

| category | precision | recall | F1 | support | predicted | called_BENIGN |
|---|---|---|---|---|---|---|
| BENIGN | 0.9956 | 0.9971 | 0.9963 | 456594 | 457282 | — |
| DoS GoldenEye | 0 | — | 0 | 0 | 128 | 0 |
| DoS Hulk | 0 | — | 0 | 0 | 830 | 0 |
| DoS Slowhttptest | 0 | — | 0 | 0 | 106 | 0 |
| DoS slowloris | 0 | — | 0 | 0 | 185 | 0 |
| FTP-Patator | 0 | — | 0 | 0 | 60 | 0 |
| Heartbleed | 0 | — | 0 | 0 | 5 | 0 |
| SSH-Patator | 0 | — | 0 | 0 | 214 | 0 |
| Infiltration | — | 0 | 0 | 36 | 0 | 34 |
| Web Attack - Brute Force | — | 0 | 0 | 1507 | 0 | 1357 |
| Web Attack - Sql Injection | — | 0 | 0 | 21 | 0 | 9 |
| Web Attack - XSS | — | 0 | 0 | 652 | 0 | 624 |

Dashes indicate a missing denominator. Classes absent from both truth and predictions on this day have no measurable performance.

### Full confusion matrix

Rows are recorded classes and columns are predictions. The CSV preserves the full names and integer counts.

| Actual | BENIGN | DoS GoldenEye | DoS Hulk | DoS Slowhttptest | DoS slowloris | FTP-Patator | Heartbleed | SSH-Patator | Infiltration | Web Attack - Brute Force | Web Attack - Sql Injection | Web Attack - XSS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BENIGN | 455258 | 125 | 811 | 32 | 91 | 60 | 3 | 214 | 0 | 0 | 0 | 0 |
| DoS GoldenEye | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS Hulk | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS Slowhttptest | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS slowloris | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| FTP-Patator | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Heartbleed | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SSH-Patator | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Infiltration | 34 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| Web Attack - Brute Force | 1357 | 0 | 1 | 66 | 83 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Web Attack - Sql Injection | 9 | 3 | 1 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Web Attack - XSS | 624 | 0 | 17 | 4 | 7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### Most frequent incorrect predictions

| actual | predicted | flows |
|---|---|---|
| Web Attack - Brute Force | BENIGN | 1357 |
| BENIGN | DoS Hulk | 811 |
| Web Attack - XSS | BENIGN | 624 |
| BENIGN | SSH-Patator | 214 |
| BENIGN | DoS GoldenEye | 125 |
| BENIGN | DoS slowloris | 91 |
| Web Attack - Brute Force | DoS slowloris | 83 |
| Web Attack - Brute Force | DoS Slowhttptest | 66 |
| BENIGN | FTP-Patator | 60 |
| Infiltration | BENIGN | 34 |
| BENIGN | DoS Slowhttptest | 32 |
| Web Attack - XSS | DoS Hulk | 17 |

### Most frequent destination ports and protocols by outcome

| group | port | protocol | n |
|---|---|---|---|
| Attack called another attack | 80 | 6 | 190 |
| Attack called another attack | 444 | 6 | 2 |
| FN | 80 | 6 | 1990 |
| FN | 444 | 6 | 34 |
| FP | 80 | 6 | 864 |
| FP | 22 | 6 | 214 |
| FP | 21 | 6 | 60 |
| TN | 53 | 17 | 175791 |
| TN | 443 | 6 | 87586 |
| TN | 80 | 6 | 43646 |

### Measurements by outcome

The table gives medians. The accompanying quantiles CSV contains the 10th, 50th and 90th percentiles for all nine inputs and seven derived measurements.

| Feature | Attack called another attack | FN | FP | TN |
|---|---|---|---|---|
| Flow Duration | 76 | 5540461 | 227 | 22736 |
| Total Fwd Packets | 1 | 3 | 2 | 2 |
| Total Backward Packets | 1 | 1 | 0 | 2 |
| Total Length of Fwd Packets | 0 | 0 | 0 | 60 |
| Total Length of Bwd Packets | 0 | 0 | 0 | 108 |
| SYN Flag Count | 0 | 0 | 0 | 0 |
| ACK Flag Count | 1 | 0 | 1 | 0 |
| Destination Port | 80 | 80 | 80 | 123 |
| Protocol | 6 | 6 | 6 | 6 |
| Forward packet share | 0.5 | 0.75 | 1 | 0.5 |
| Forward byte share | 0.1263 | 0.3784 | 0.25 | 0.3351 |
| Packets/s | 26315.7895 | 0.7354 | 8830.0651 | 198.8563 |
| Payload bytes/s | 0 | 0 | 0 | 8587.0538 |
| Bytes/packet | 0 | 0 | 0 | 53 |
| First SYN indicator/packets | 0 | 0 | 0 | 0 |
| First ACK indicator/packets | 0.5 | 0 | 0.5 | 0 |

### Exact feature overlap

95 flows shared their exact nine-feature vector with another recorded class on this day. Even an oracle choosing the most frequent label per vector would make at least 33 category errors on these rows. This is a finite-sample lower bound. Sparse continuous durations can conceal near-overlap.

Attack flows with an exact feature match to at least one BENIGN vector in the reconstructed capped training sample:

| label | n |
|---|---|
| Web Attack - XSS | 5 |

### Feature importance

Frozen forest impurity importance and Thursday binary F1 loss after shuffling one feature. Repeated five times on the same seeded uniform 100,000-flow sample (463 attacks, baseline F1 0.1169). SD measures shuffle variation only.

| Feature | Impurity share | Mean F1 loss | SD |
|---|---|---|---|
| Destination Port | 0.2426 | 0.1068 | 0.0015 |
| Protocol | 0.049 | 0.0938 | 0.0034 |
| Total Length of Fwd Packets | 0.095 | 0.0847 | 0.0058 |
| ACK Flag Count | 0.0232 | 0.0782 | 0.0027 |
| Total Length of Bwd Packets | 0.2112 | 0.0619 | 0.0052 |
| SYN Flag Count | 0.0233 | -0 | 0.0012 |
| Total Backward Packets | 0.0951 | -0.0168 | 0.0081 |
| Total Fwd Packets | 0.0832 | -0.0284 | 0.0069 |
| Flow Duration | 0.1774 | -0.0765 | 0.0054 |

Correlation and physically implausible shuffled combinations affect these values. Impurity importance can favor features with many possible split points. Neither statistic establishes causation.

### Candidate measurements

Single-feature ROC-AUC treats larger values as more attack-like. Values below 0.5 indicate a reversed association. AUC uses only defined values. These marginal associations do not establish incremental benefit.

| Feature | Undefined | Thursday AUC |
|---|---|---|
| Forward packet share | 0 | 0.7347 |
| Forward byte share | 43035 | 0.5907 |
| Packets/s | 342 | 0.1621 |
| Payload bytes/s | 342 | 0.0697 |
| Bytes/packet | 0 | 0.1276 |
| First SYN indicator/packets | 0 | 0.4849 |
| First ACK indicator/packets | 0 | 0.4245 |
