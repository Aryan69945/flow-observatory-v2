# Flow Observatory live detection lab

## Run the demonstration

From the project root on the prepared Windows laptop, start both servers with:

```powershell
.\.venv\Scripts\python.exe start.py
```

1. Open http://127.0.0.1:5173 and select **Live capture**. Choose **Local HTTP demo** and start capture. This Npcap interface observes IPv4 TCP and UDP on loopback port 18765.
2. Under **Traffic Lab**, choose **ordinary**, set two requests and a ten-second limit, and click **Run scenario**. Watch packet activity and the completed flows. Each eligible TCP flow carries its own model score.
3. Wait five seconds. Select **connection-burst**, eight requests, ten seconds. With the default five-event/five-second threshold, a source making sufficient new connections triggers a warning. Open Recent alerts to inspect the reason and matching flow IDs. Mark the alert reviewed.
4. Inspect **Lab evaluation**. A security-test run can trigger a behavioural warning while the Random Forest calls every eligible flow BENIGN. Reset-only flows can provide behavioural evidence while leaving ML evaluation unknown. Use Stop lab traffic to interrupt generation or close the receiver. Stop capture releases Npcap.
5. To demonstrate a separate same-device application, start loopback capture, leave the lab receiver stopped, then run `.\.venv\Scripts\python.exe live_demo_sender.py`. Four ordinary requests and two marked requests pass over actual TCP connections. Marker events have their own informational method. Generator ground-truth evaluation applies to dashboard-launched scenarios.

## Another device on the LAN

Choose the physical Wi-Fi or Ethernet adapter showing the laptop's private IPv4 address. Start capture, then click **Listen for external sender (90 s)**. Confirm that Receiver shows the selected IP and port 18765. Copy live_demo_sender.py to your authorised second device and run the command below with the displayed laptop IP:

```text
python live_demo_sender.py send LAPTOP_IP
```

Both devices need a reachable private LAN path. Client isolation, a different subnet without routing or Windows Firewall can block the receiver. A bind error indicates a port conflict or unavailable interface. A refusal or timeout provides no evidence of a completed classified flow. The app makes no firewall changes. The browser dashboard and API stay on loopback. Normal Wi-Fi capture can observe traffic to or from the selected laptop address. Other devices' unicast exchanges generally stay outside that view.

## What is measured

Npcap non-promiscuous capture → Scapy IPv4 decoding → bidirectional flow state → feature validation → saved Random Forest. The rule engine reads packet/flow observations independently. FastAPI streams bounded snapshots over /api/live/ws twice per second. Recent results are in memory. The capture meter resets for each new session.

TCP uses the opening SYN direction, elapsed capture microseconds through the first FIN, directional packet counts and TCP payload-byte totals, SYN and ACK indicators on the first packet, destination port and protocol 6. The exact nine-feature order, artifact SHA-256, feature count and eight trained classes are checked against the deployment contract at capture startup. The model uses its original unscaled inputs. Each score is the maximum predict_proba estimate. Class names and frozen benchmark evidence are recorded in MODEL_VALIDATION.md. A model label is a hypothesis and live accuracy has no independent validation here.

FIN closes a TCP flow. A witnessed initiating SYN, responder SYN-ACK and valid two-direction measurements are required for inference. RST, malformed, partial, timed-out and interrupted flows can be unscored. Adjacent identical packet bytes and timestamps are deduplicated. UDP datagrams are grouped by the first observed direction, with reverse packets attached to that flow. Five idle seconds, 120 seconds of age or capture stop ends a UDP observation. UDP exporter boundary equivalence remains unverified, so those rows show measured counts and an explicit unclassified status. Packet loss, NIC offload, fragmentation, a missing handshake and loopback segmentation limit fidelity. No live five-minute forecast is issued.

## Lab controls and interpretation

The built-in generator targets only the dedicated IPv4 loopback fixture. Each run accepts 1–24 requests and a 2–60 s deadline. Ordinary and short-connection scenarios use separate connections, repeated requests reuse connections, small transfers return 1 KiB, and modest streams periodically reconnect. Burst requests open fresh connections at most four times per second. The refusal fixture reserves a single local port without listening. The LAN receiver permits private/loopback addresses, expires after 90 seconds, and limits concurrent clients and request headers. No payloads are retained in the dashboard.

The rules count new connections, distinct destination ports and responder resets per source. Defaults are five events in five seconds. Thresholds apply to the current capture and can be set from 2–32 events and 1–60 s. Cooldown suppresses repeated alerts from one rule/source for one window. Rules retain at most 64 samples per source/rule and 4096 keys. The meter caps active TCP and UDP state separately at 4096 and retains 60 recent flows and 60 alerts. Counts at capacity may understate activity. Single-packet demo markers are informational. Non-benign ML predictions generate separate model alerts.

The generator records scenario, times and local ephemeral ports. After inference, evaluation matches these to captured flows and behavioural alerts, excluding marker events. One run is one observation. Normal scenarios are negative and the two security-test scenarios are positive. The two confusion matrices measure agreement with that experimental convention. They appear when both scenario types have eligible observations. Scoring excludes stopped/failed runs and abstentions. Latency uses capture event time minus generator start and excludes browser delivery delay. The join uses a short drain period and bounded history. Negative judgements abstain when all generated connections cannot be matched. Let the rule window clear between scenarios to limit overlap from earlier activity. The latest 32 runs are held in memory.

## Reproduce verification

Run the project Python with `-m pytest -q`. With the application up and capture stopped, run `check_traffic_lab.py` for seven real Npcap scenarios. The probe emits JSON for every run including attempts, observed packets/flows, ML predictions, rule reasons and latency. Use `node node_modules/vite/bin/vite.js build` for the frontend build.

## Recorded Windows acceptance run

Each scenario started a fresh capture. Packets include TCP teardown. All 17 scored connections received BENIGN predictions. Behavioural test agreement was TN 5, FP 0, FN 0, TP 2. ML agreement was TN 5, FP 0, FN 1, TP 0 with one abstention. These seven harmless runs measure fixture behaviour only.

| Generated scenario | Requests | Captured packets | Observed flows | ML scored | Behavioural alerts | First alert (s) |
|---|---:|---:|---:|---:|---:|---:|
| ordinary | 2 | 22 | 2 | 2 | 0 | — |
| repeated | 3 | 19 | 1 | 1 | 0 | — |
| small-transfer | 2 | 22 | 2 | 2 | 0 | — |
| short-connections | 3 | 33 | 3 | 3 | 0 | — |
| modest-stream | 4 | 23 | 1 | 1 | 0 | — |
| connection-burst | 8 | 88 | 8 | 8 | 1 | 1.012 |
| failed-connections | 6 | 60 | 30 | 0 | 6 | 2.024 |

Six refused application connections produced 30 wire-level SYN/reset exchanges on Windows. Repeated wire attempts appear in the observations. No refused flow met classifier eligibility. The probe received WebSocket updates, reviewed a burst alert and verified stop/restart between scenarios. The external-sender loopback check observed 66 packets, six BENIGN classifications and two marker events. The selected private LAN receiver accepted all six HTTP requests from a separate process on the same laptop. That run does not establish second-device packet capture. No second physical device was available. The explicit stop control interrupted an active modest-stream run and released the receiver.

The test suite passed 23 tests including bidirectional TCP features, missing driver, capture release, alert cooldown, UDP abstention and outbound TCP. The Vite production build passed with its existing size advisory. TCP observations expire at 60 seconds idle or 120 seconds total age.

## Implementation files

| Change | Files |
|---|---|
| Added rule windows, bounded receiver/generator and independent evaluation | live_rules.py, traffic_lab.py |
| Added Traffic Lab controls and evaluation tables | TrafficLab.jsx |
| Updated capture lifecycle, adapter filtering, model integrity checks, flow reconstruction, alerts and presentation | live_capture.py, live_flows.py, LiveCapture.jsx |
| Restricted the external sender to loopback/private addresses and added support for the managed receiver | live_demo_sender.py |
| Added reconstruction/rule tests and a physical acceptance probe | test_traffic_lab.py, check_traffic_lab.py |
| Extended the existing browser smoke check and handoff documentation | check_upload_ui.py, SETUP.md, CODEX_CONTEXT.md, LIVE_LAB.md |

