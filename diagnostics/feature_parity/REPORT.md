# Historical versus live flow feature parity

**Decision. The deployed live extractor and the historical reference disagree on all three scored connections.** The strongest evidence points to a mislabeled historical CSV flag column. A separate flow-direction defect affects connections where both endpoints share an IP. Neither result measures classifier accuracy.

## What was compared

The project’s prepare.py (run and FEATURES) reads the published labelled CSVs. It does not derive training features from packets. The supplied dataset identifies no verifiable original exporter binary or JVM. We therefore ran an archived CICFlowMeter V2 binary containing April 2017 classes, kept its own CSV writer, and checked its output conventions against the original eight CSV headers and all 2,830,743 numeric-valid flag rows. All 85 header fields match in order after stripping whitespace. This is evidence of compatibility, with exact publisher build identity unresolved. [UNB dataset](https://www.unb.ca/cic/datasets/ids-2017.html) · [Pinned V2 binary source](https://github.com/iPAS/TCPDUMP_and_CICFlowMeter/blob/a675053b1cdacfe3d67bdfdd3df2cfbccd1244c3/CICFlowMeters/CICFlowMeterV2/CICFlowMeter.jar)

In V2, PacketReader.nextPacket decodes packets, BasicPacketInfo.generateFlowId builds the key, FlowGenerator.addPacket maintains flow state, and BasicFlow.firstPacket/addPacket maintain counters. BasicFlow.checkFlags initializes flag indicators. FlowGenerator.dumpFlowBasedFeatures exports completed and still-open eligible flows. V2Probe.java reads internal start/end times and calls the original writer. The supplemental HistoricalProbe.java uses early public source and internal flag names. The primary comparison uses the actual V2 CSV column positions. [Early author source](https://github.com/ahlashkari/CICFlowMeter/tree/15b379ae8db327172cb4e2dd0831e0ccf6ff805c/src/main/java/cic/cs/unb/ca/jnetpcap)

On the live side, live_capture.py Demo.capture receives Npcap packets. In live_flows.py, FlowMeter.accept associates endpoints and counts packets and directional transport payload bytes, expire handles idle/age/capture-stop boundaries, and finish builds the DataFrame passed to the deployed estimator. The experiment replayed recorded packet timestamps through that meter and asserted the actual inference inputs. Column order was duration in microseconds, forward packets, backward packets, forward payload bytes, backward payload bytes, SYN indicator, ACK indicator, destination port, IP protocol number.

## Packet evidence and flow matching

One actual localhost capture contains four TCP connections, handshakes, HTTP requests and responses, two requests on one connection, ordinary teardown and one connection open at capture stop. V2 assumes Ethernet framing. Both pipelines read the same [shared PCAP](shared.pcap), with Ethernet headers substituted for loopback framing. All 44 IP packets and their timestamps were verified against the [original capture](original.pcap). Matches require the same protocol, unordered IP/port endpoint pair and exact first-packet timestamp. No nearest-time matching was needed.

| Measurement | V2 reference | Deployed live meter |
|---|---:|---:|
| Input packets | 44 | 44 |
| Flow states / emitted records | 10 / 7 | 4 / 4 |
| Matched / unmatched emitted records | 4 / 3 | 4 / 0 |
| Scored by deployed model | — | 3 (all BENIGN) |

V2 had six finished and four active states before export and omitted three single-packet states. Two unmatched CSV records were teardown fragments and one was the other direction of an equal-IP connection. The live meter suppressed nine teardown packets and emitted one unscored incomplete record. Comparisons below refer to the four matched records. [Unmatched rows](unmatched_reference.csv) · [Packet ledger](packet_ledger.csv)

## Field agreement

| Fields | Equal | Largest absolute difference | Interpretation |
|---|---:|---:|---|
| Start timestamp, source/destination IP and port, protocol | 4/4 each | 0 | Same initial packet and direction |
| End timestamp and duration | 3/4 each | 524 µs | Equal-IP split changes the final packet and model duration |
| Forward / backward packets | 3/4 each | 2 / 4 packets | Equal-IP split changes both model counts |
| Forward / backward payload bytes | 4/4 and 3/4 | 0 / 40 bytes | Reverse payload missing from historical primary row |
| CSV SYN Flag Count | 0/4 | 1 | Different first-packet bit supplied to model |
| CSV ACK Flag Count | 4/4 | 0 | Both use first-packet ACK |
| FIN / RST indicators | 4/4 each | 0 | Coincident zero values on these starts. Neither is a model input |

[Every historical/live value, signed difference, reason and model-input flag](field_comparison.csv) · [Per-feature statistics](field_stats.csv) · [Live records](live.csv)

For example, client port 64587 produced 3,008 µs, 6/6 packets and 82/80 payload bytes in both meters. Its CSV SYN value was 0 and its live value was 1. Client port 64588 used the same IP at both ends. V2's primary row contained 2,028 µs, 6/0 packets and 41/0 bytes. The live row contained 1,504 µs, 4/4 packets and 41/40 bytes. The distinct-address incomplete connection on port 64590 agreed on duration, counts and bytes despite differing scoring eligibility.

## Causes and scope

- **Flag serialization.** V2 checks flags on the first packet only. Its writer iterates a HashMap whose observed order was RST, PSH, ECE, SYN, ACK, FIN, URG, CWR. Its header says FIN, SYN, RST, PSH, ACK, URG, CWE, ECE. Thus the CSV slot named SYN held the first PSH bit. ACK retained its intended position. In the original data SYN Flag Count equaled Fwd PSH Flags on every numeric-valid row, including 131,478 nonzero cases. The first-packet convention explains live SYN=1 and ACK=0 for handshake-start flows. The four live records actually included 11, 7, 7 and 6 ACK-bearing packets. There is no evidence that missing ACK packets or a mid-handshake reset caused the flag mismatch. [Original column audit](original_column_audit.csv) · [Raw V2 CSV](v2_raw.csv)
- **Direction.** V2 orders addresses without a port tie-break for identical addresses and uses address equality to assign direction inside a flow. A reversed equal-IP packet can create a separate key. The live meter uses endpoints including ports and correctly combines the two directions in this example.
- **Boundaries.** V2 closes on first FIN and can export subsequent multi-packet teardown fragments. The live meter suppresses late tails and restricts scoring to eligible completed flows. At EOF the historical exporter includes eligible open rows. Live marks incomplete flows unclassified. RST handling differs in code (live ends the flow unscored). The primary trace did not exercise an RST termination.
- **Duplicate and timing sensitivity.** In separate offline variants an identical packet record increased V2's forward count from 6 to 7 and bytes from 82 to 123. Live suppressed it. Repeating the segment one microsecond later increased both counts and byte totals. This tests duplicate semantics, without establishing behavior for every real retransmission. A 61-second gap left the V2 primary row intact but triggered live idle expiry after two forward packets. A 121-second gap produced three V2 CSV rows and one unscored live timeout record. V2's five-second activity interval is distinct from its 120-second flow-age boundary. [Sensitivity results](sensitivity.csv)
- **Training support.** All three live-scored records (100%) had protocol 6, named SYN=1, ACK=0 and positive backward packet count. Zero of 1,668,422 training rows had that combination. This is an empirical joint-support check on three local HTTP connections. It cannot estimate the fraction of general network traffic outside training support.

## Minimal corrections and regression evidence

1. Introduce a versioned model-input adapter for the historical CSV named SYN slot. Preserve true wire SYN, ACK and full-flow observations separately. An isolated offline projection applied the first PSH bit only. Exact agreement on all nine inputs rose from **0/4 to 3/4**, or **0/3 to 2/3** among scored flows. No projected vector was used for inference. Risk is binding the adapter to the wrong exporter/JVM convention. Before enabling it, add paired fixtures with initial PSH and ACK and independently verify provenance on a labelled original-day capture.
2. Keep endpoint/port direction for live telemetry. Use distinct loopback addresses for demonstrations requiring a direct historical comparison, and tag equal-IP flows as directionally incompatible with the reference. Reproducing V2's split in live telemetry would lose valid reverse traffic. Test both address configurations, requiring counts and bytes by direction.
3. Keep incomplete, timed-out and late-tail records identifiable and preserve their scoring eligibility. If historical-style export becomes necessary, implement a separate offline mode and test row counts, boundaries, duplicated records, RST and EOF against golden PCAPs. Copying exporter fragments into live scoring could generate multiple decisions for one connection.

The diagnostic projection changes only one feature interpretation. It cannot reconcile segmentation, duplicate policy or same-IP direction. The production model, thresholds, training data and deployed feature code were untouched. All 23 existing tests passed. The integration check verified 483 Friday replay batches, 469 forecasts, two resumes, reset and preserved evaluation matrix/AUC. Seven model artifact hashes were verified. An independent real Npcap sanity transfer again produced one bidirectional flow (4/4 packets, 3/2 payload bytes). It was excluded from the paired experiment. No accuracy improvement was tested or established.

## Reproduction on this workstation

From the project root, keep the saved PCAPs for deterministic replay. The reference uses the local x64 Azul JDK 8 in .tools/parity-build, v2.jar (SHA-256 103e804c7164c46235cfad88bc4c965d8e85749c02deb3ee2d58340f70378121), Npcap, and the author's jnetpcap-1.4.r1425 JNI distribution in .tools/parity-cic/jnetpcap/win. [JDK archive](https://cdn.azul.com/zulu/bin/zulu8.98.0.201-ca-jdk8.0.514-win_x64.zip) · [Author repository snapshot](https://github.com/ahlashkari/CICFlowMeter/tree/98a5ebad0df579cc8b43eedd3421b3ae87699901)

~~~powershell
.\diagnostics\feature_parity\run_v2.ps1
.\.venv\Scripts\python.exe compare_feature_parity.py
.\.venv\Scripts\python.exe parity_edge_cases.py
.\.venv\Scripts\python.exe audit_parity_evidence.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe check_integration.py
.\.venv\Scripts\python.exe verify_flow_ratios.py
~~~

The integration check uses the project servers and the last check uses local Npcap. The controlled capture generator is capture_feature_parity.py. Preserve the original capture when collecting additional fixtures. [Machine-readable results and shared PCAP hash](summary.json) · [Reference boundary ledger](v2_boundaries.csv)
