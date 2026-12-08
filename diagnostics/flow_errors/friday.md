## Friday results

703,193 flows. Binary counts are TN 412,094, FP 2,176, FN 203,890, TP 85,033. Exact category accuracy is 58.60%. Binary recall is 29.43%.

### Per-class metrics

| category | precision | recall | F1 | support | predicted | called_BENIGN |
|---|---|---|---|---|---|---|
| BENIGN | 0.669 | 0.9947 | 0.8 | 414270 | 615984 | — |
| DoS GoldenEye | 0 | — | 0 | 0 | 521 | 0 |
| DoS Hulk | 0 | — | 0 | 0 | 86035 | 0 |
| DoS Slowhttptest | 0 | — | 0 | 0 | 79 | 0 |
| DoS slowloris | 0 | — | 0 | 0 | 99 | 0 |
| FTP-Patator | 0 | — | 0 | 0 | 96 | 0 |
| Heartbleed | 0 | — | 0 | 0 | 3 | 0 |
| SSH-Patator | 0 | — | 0 | 0 | 376 | 0 |
| Bot | — | 0 | 0 | 1966 | 0 | 1966 |
| DDoS | — | 0 | 0 | 128027 | 0 | 43698 |
| PortScan | — | 0 | 0 | 158930 | 0 | 158226 |

Dashes indicate a missing denominator. Classes absent from both truth and predictions on this day have no measurable performance.

### Full confusion matrix

Rows are recorded classes and columns are predictions. The CSV preserves the full names and integer counts.

| Actual | BENIGN | DoS GoldenEye | DoS Hulk | DoS Slowhttptest | DoS slowloris | FTP-Patator | Heartbleed | SSH-Patator | Bot | DDoS | PortScan |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BENIGN | 412094 | 327 | 1578 | 42 | 91 | 1 | 3 | 134 | 0 | 0 | 0 |
| DoS GoldenEye | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS Hulk | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS Slowhttptest | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DoS slowloris | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| FTP-Patator | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Heartbleed | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SSH-Patator | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Bot | 1966 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DDoS | 43698 | 193 | 84100 | 36 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| PortScan | 158226 | 1 | 357 | 1 | 8 | 95 | 0 | 242 | 0 | 0 | 0 |

### Most frequent incorrect predictions

| actual | predicted | flows |
|---|---|---|
| PortScan | BENIGN | 158226 |
| DDoS | DoS Hulk | 84100 |
| DDoS | BENIGN | 43698 |
| Bot | BENIGN | 1966 |
| BENIGN | DoS Hulk | 1578 |
| PortScan | DoS Hulk | 357 |
| BENIGN | DoS GoldenEye | 327 |
| PortScan | SSH-Patator | 242 |
| DDoS | DoS GoldenEye | 193 |
| BENIGN | SSH-Patator | 134 |
| PortScan | FTP-Patator | 95 |
| BENIGN | DoS slowloris | 91 |

### Most frequent destination ports and protocols by outcome

| group | port | protocol | n |
|---|---|---|---|
| Attack called another attack | 80 | 6 | 84696 |
| Attack called another attack | 22 | 6 | 242 |
| Attack called another attack | 19 | 6 | 30 |
| FN | 80 | 6 | 43701 |
| FN | 8080 | 6 | 1421 |
| FN | 443 | 6 | 240 |
| FP | 80 | 6 | 2038 |
| FP | 22 | 6 | 134 |
| FP | 443 | 6 | 3 |
| TN | 53 | 17 | 180810 |
| TN | 443 | 6 | 79399 |
| TN | 80 | 6 | 43862 |

### Measurements by outcome

The table gives medians. The accompanying quantiles CSV contains the 10th, 50th and 90th percentiles for all nine inputs and seven derived measurements.

| Feature | Attack called another attack | FN | FP | TN |
|---|---|---|---|---|
| Flow Duration | 1006911 | 53 | 376 | 46975 |
| Total Fwd Packets | 3 | 1 | 2 | 2 |
| Total Backward Packets | 5 | 1 | 0 | 2 |
| Total Length of Fwd Packets | 26 | 2 | 0 | 70 |
| Total Length of Bwd Packets | 11607 | 6 | 0 | 128 |
| SYN Flag Count | 0 | 0 | 0 | 0 |
| ACK Flag Count | 0 | 0 | 1 | 0 |
| Destination Port | 80 | 2022 | 80 | 80 |
| Protocol | 6 | 6 | 6 | 6 |
| Forward packet share | 0.375 | 0.5 | 1 | 0.5 |
| Forward byte share | 0.0022 | 0.25 | 1 | 0.3356 |
| Packets/s | 7.9736 | 37735.8491 | 5882.3529 | 83.6016 |
| Payload bytes/s | 10592.2529 | 126984.127 | 0 | 5063.9416 |
| Bytes/packet | 1292.5556 | 4 | 0 | 67 |
| First SYN indicator/packets | 0 | 0 | 0 | 0 |
| First ACK indicator/packets | 0 | 0 | 0.5 | 0 |

### Exact feature overlap

177 flows shared their exact nine-feature vector with another recorded class on this day. Even an oracle choosing the most frequent label per vector would make at least 51 category errors on these rows. This is a finite-sample lower bound. Sparse continuous durations can conceal near-overlap.

Attack flows with an exact feature match to at least one BENIGN vector in the reconstructed capped training sample:

| label | n |
|---|---|
| DDoS | 1 |
