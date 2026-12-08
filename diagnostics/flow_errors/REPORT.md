# Deployed flow classifier error analysis

## Decision

Prioritize checking exporter compatibility before training another live classifier. The recorded benchmark also shows a distinct class-coverage problem. These are two different failure modes. This audit made no deployment writes, selected no new model and changed no thresholds.

## Evaluation protocol and evidence

Only the nine measurements in model_contract.json entered the frozen classifier. The script verified the detector SHA-256 before and after inference. Monday–Wednesday are the original training days. All 458,810 Thursday validation flows were scored. Improvement priorities were written before Friday was opened in the final evaluation. All 703,193 Friday flows were then scored once in that stage. Earlier project work had published Friday scores, so Friday is a historical held-out benchmark with known prior results. Dates, labels and ground-truth categories were used for splitting and post-prediction error analysis only.

| Day | Binary accuracy | Attack precision | Attack recall | Attack F1 | Exact category accuracy |
|---|---:|---:|---:|---:|---:|
| Thursday | 99.27% | 12.57% | 8.66% | 0.103 | 99.23% |
| Friday | 70.70% | 97.50% | 29.43% | 0.452 | 58.60% |

Each linked report includes the full confusion matrix with BENIGN, per-class precision, recall, F1, support, predicted counts, error pair rankings and feature distributions. A missing denominator is shown as a dash. Training attack families have zero true support on both evaluation days, so their held-out recall is unmeasurable. All true attack families on these days have zero exact-category recall.

- [Thursday validation results](thursday.md) · [Full matrix CSV](thursday_matrix.csv) · [All feature quantiles](thursday_quantiles.csv)
- [Friday final results](friday.md) · [Full matrix CSV](friday_matrix.csv) · [All feature quantiles](friday_quantiles.csv)
- [Training support and sampling](training_support.csv) · [Experiment priorities recorded before final evaluation](validation_priorities.md)

## Why attacks were missed

**The output vocabulary cannot name any of the actual Thursday or Friday attack families.** This explains the zero exact-category attack recall completely. It only partly explains why a flow is assigned BENIGN. The forest did generalize some attack-like patterns across labels. Its most common attack-to-attack error on Friday was **84,100 DDoS flows called DoS Hulk**. Those count as binary detections and incorrect family assignments.

| True family | Support | Classified BENIGN | Miss rate |
|---|---:|---:|---:|
| Thursday Web Attack - Brute Force | 1,507 | 1,357 | 90.05% |
| Thursday Web Attack - XSS | 652 | 624 | 95.71% |
| Thursday Infiltration | 36 | 34 | 94.44% |
| Thursday Web Attack - Sql Injection | 21 | 9 | 42.86% |
| Friday PortScan | 158,930 | 158,226 | 99.56% |
| Friday DDoS | 128,027 | 43,698 | 34.13% |
| Friday Bot | 1,966 | 1,966 | 100% |

Friday misses had a median duration of 53 microseconds, one forward and one backward packet, and four payload bytes per packet. Attacks assigned a known attack label had medians of roughly one second, three forward and five backward packets, and 1,293 payload bytes per packet. Short isolated exchanges offer little evidence of a scan across many destinations. That interpretation is consistent with the PortScan errors. These medians pool different attack families and cannot isolate the causal effect of duration or payload size. Thursday had a different error profile, with a median missed-flow duration of 5.54 seconds.

## Why benign flows were flagged

Of 2,176 Friday false positives, 2,038 were TCP port 80 and 1,578 received the DoS Hulk label. The same day contained 43,862 correctly cleared TCP port-80 flows. The port-80 false-positive rate among benign TCP port-80 flows was 4.44%, versus 0.53% across all benign flows. Typical false positives were short with little return traffic. Their median duration was 376 microseconds and median backward-packet count was zero. Correctly cleared benign flows had medians of 46,975 microseconds and two return packets. On Thursday, 864 of 1,336 false positives used TCP port 80. This implicates service-conditioned errors and warrants matched comparisons within service. It does not establish that the port alone caused an individual prediction.

## Which features distinguish traffic?

Destination port had the highest impurity importance (0.243). On the Thursday permutation sample, shuffling destination port lowered binary F1 by 0.107 on average. Protocol, forward payload bytes and the ACK indicator also mattered. Shuffling duration increased F1 by 0.077 on this sample despite its high training impurity importance. That divergence is evidence of unstable predictive relationships across days. Correlations, rare positives and impossible combinations after shuffling complicate interpretation.

Some recorded classes are indistinguishable on all nine inputs. Thursday had 95 flows in cross-label exact-match groups and Friday had 177. Their minimum unavoidable exact-class errors were 33 and 51, respectively. Exact collisions therefore explain only a small measured subset of errors. Continuous features make exact equality stringent. Broader distribution overlap, coarse labels, split-specific attack schedules and missing behavioural context are plausible contributors. The experiment cannot assign causal percentages to them. The chronological split offers no independent test of separability among the seven named training attacks.

## Imbalance and distribution shift

The training cap retained 25,000 of 1,401,916 BENIGN flows and 25,000 of 231,072 Hulk flows. Other attack families contributed between 11 and 10,293 examples, each on a single training day. The 11 Heartbleed records are inadequate for a stable generalization estimate. No held-out Heartbleed positives exist to measure the effect of that rarity. Every Friday attack family had **zero** training examples. Changing class weights cannot supply examples of a missing category. Thursday’s high accuracy was dominated by 456,594 benign flows out of 458,810. Friday had a much larger attack fraction. Accuracy comparisons across those days mix prevalence and conditional performance.

## Live extractor investigation

The meter scores eligible TCP connections after a witnessed initiating SYN, a responder SYN-ACK, packets in both directions and FIN. Consequently every live-scored row has Protocol 6, SYN Flag Count 1, ACK Flag Count 0 and positive backward packets. **Zero cleaned Monday–Wednesday flows matched even these four necessary conditions.** On Thursday, eight benign flows and zero attack flows matched. The criterion is weaker than full capture eligibility. This finding establishes joint input distribution shift before any inference, even though feature names and ordering agree. It does not identify whether exporter semantics, flow segmentation, capture conditions or preprocessing caused it. Offline detector scores cannot quantify live accuracy.

Reproduce this check with DuckDB against data/flows.parquet:

```sql
SELECT CAST(minute AS DATE) AS day, label, COUNT(*) AS total,
       COUNT(*) FILTER (WHERE Protocol=6 AND "SYN Flag Count"=1
           AND "ACK Flag Count"=0 AND "Total Backward Packets">0) AS matches
FROM read_parquet('data/flows.parquet')
WHERE minute < '2017-07-07'
GROUP BY ALL ORDER BY day,label;
```

An independent live probe sent three payload bytes forward and two back on a fresh TCP loopback connection. Npcap and the existing meter produced eight packets, a 1,921-microsecond duration and the expected payload totals. Verified measurements were 0.5 forward packet share, 0.6 forward byte share, 0.625 bytes per packet, about 4,164 packets/s and 2,603 payload bytes/s. Dividing the first SYN/ACK indicators by packet count yielded 0.125 and 0. These are first-packet indicators per packet, **not counts of every flagged packet**. In the eligible live population the SYN ratio merely recodes inverse packet count and the ACK ratio is constant. All seven candidates were tested against the actual model input captured by the probe. This verifies arithmetic and availability on eligible TCP flows. Cross-exporter equivalence and predictive benefit require separate evidence.

Packets/s and bytes/s divide by duration in seconds. Treat zero duration as undefined. Forward byte share is undefined for zero total bytes. Thursday had 342 zero-duration rows and 43,035 undefined forward byte shares. On Thursday, forward packet share had marginal AUC 0.735. Larger bytes/packet and bytes/s were associated with benign labels (attack AUC 0.128 and 0.070). Univariate associations and deterministic transforms cannot prove improved out-of-sample discrimination. Very short durations amplify timing noise. Prefer an explicit missing-value policy and log transform in any subsequent experiment.

## Next experiments in priority order

For live deployment, first replay identical packet captures through the historical exporter and the live meter. Join flows by endpoints and times and compare direction, flags, duration, payload accounting and eligibility. Collect independently annotated captures from the intended network after resolving measurement differences. For recorded classification, use the four [validation-selected priorities](validation_priorities.md). Evaluate binary alerting and category naming separately. Pre-register thresholds and use a new capture day for confirmation. Use session-level resampling for uncertainty because adjacent flows from the same attack are correlated.

## Reproduction

From the project root, run the project Python with diagnose_flow_errors.py for the training and Thursday diagnostics. The --final option also scores Friday. verify_flow_ratios.py uses the local Npcap interface and an ephemeral localhost port to check live feature construction. Both scripts read the deployed detector. The capped training subset was reconstructed using the original hash ordering. Equal sort keys can affect membership at a sampling boundary, so the exact-match comparison to sampled training vectors is approximate in that respect.
