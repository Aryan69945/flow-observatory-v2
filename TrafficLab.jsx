import React, { useState } from "react";
const patterns = [
  "ordinary",
  "repeated",
  "small-transfer",
  "short-connections",
  "modest-stream",
  "connection-burst",
  "failed-connections",
];
export default function TrafficLab({ data, post, disabled }) {
  const [pattern, choose] = useState("ordinary"),
    [volume, count] = useState(8),
    [duration, seconds] = useState(10);
  const [threshold, thresholdTo] = useState(5),
    [window, windowTo] = useState(5);
  const runs = data?.lab_runs || [];
  function matrix(key) {
    const observed = runs.filter(
      (r) =>
        ["finished", "duration reached"].includes(r.state) &&
        typeof r[key] === "boolean",
    );
    if (!observed.some((r) => r.test) || !observed.some((r) => !r.test))
      return "Awaiting eligible normal and security-test runs";
    return ["TN", "FP", "FN", "TP"]
      .map(
        (v, i) =>
          v +
          " " +
          observed.filter((r) => 2 * Number(r.test) + Number(r[key]) === i)
            .length,
      )
      .join(" · ");
  }
  return (
    <>
      <section>
        <h2>Traffic Lab</h2>
        <p>
          Generate measured HTTP traffic on the dedicated loopback port.
          Connection bursts and refused connections are harmless security-test
          scenarios. Allow the rule window to clear between evaluation runs.
        </p>
        <div className="controls">
          <label>
            Scenario{" "}
            <select value={pattern} onChange={(e) => choose(e.target.value)}>
              {patterns.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
          <label>
            Requests{" "}
            <input
              type="number"
              min="1"
              max="24"
              value={volume}
              onChange={(e) => count(+e.target.value)}
            />
          </label>
          <label>
            Duration limit (s){" "}
            <input
              type="number"
              min="2"
              max="60"
              value={duration}
              onChange={(e) => seconds(+e.target.value)}
            />
          </label>
          <button
            disabled={
              disabled ||
              !data?.running ||
              data?.local_ip !== "127.0.0.1" ||
              data?.traffic ||
              data?.receiver
            }
            onClick={() => post("lab/run", { pattern, volume, duration })}
          >
            Run scenario
          </button>
          <button
            disabled={disabled || (!data?.traffic && !data?.receiver)}
            onClick={() => post("stop-traffic")}
          >
            Stop lab traffic
          </button>
        </div>
        <p>
          Receiver ·{" "}
          {data?.receiver ? data.receiver + ":" + data.port : "Stopped"}
        </p>
        <button
          disabled={
            disabled || !data?.running || data?.receiver || data?.traffic
          }
          onClick={() => post("lab/receiver")}
        >
          Listen for external sender (90 s)
        </button>
      </section>
      <section>
        <h2>Behavioural thresholds</h2>
        {data?.thresholds && <p>Active settings · {data.thresholds.count} observations in {data.thresholds.window} seconds</p>}
        <p>
          Per source, count new TCP connections, distinct destination ports or
          responder resets. One alert per rule per window.
        </p>
        <div className="controls">
          <label>
            Count{" "}
            <input
              type="number"
              min="2"
              max="32"
              value={threshold}
              onChange={(e) => thresholdTo(+e.target.value)}
            />
          </label>
          <label>
            Window (s){" "}
            <input
              type="number"
              min="1"
              max="60"
              value={window}
              onChange={(e) => windowTo(+e.target.value)}
            />
          </label>
          <button
            disabled={disabled || !data?.running}
            onClick={() => post("lab/rules", null, { threshold, window })}
          >
            Apply thresholds
          </button>
        </div>
      </section>
      <section>
        <h2>Lab evaluation</h2>
        <p>
          One observation per generated run. Positive means a security-test
          scenario. Unknown means insufficient matched capture evidence.
          Latencies use capture timestamps relative to generator start.
        </p>
        <p>
          ML · {matrix("ml")}
          <br />
          Behavioural rules · {matrix("behaviour")}
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Scenario / state",
                  "Ground truth",
                  "Attempts / replies / refusals",
                  "Matched flows / packets",
                  "ML prediction(s)",
                  "Rules",
                  "ML / rule latency (s)",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.pattern} · {r.error || r.state}
                  </td>
                  <td>{r.test ? "Security test" : "Ordinary"}</td>
                  <td>
                    {r.attempts} / {r.success} / {r.refused}
                  </td>
                  <td>
                    {r.observed ?? "—"} / {r.packets ?? "—"}
                  </td>
                  <td>
                    {[...new Set(r.predictions)].join(", ") || "Unscored"}
                  </td>
                  <td>
                    {r.rules?.join(", ") ||
                      (r.behaviour === false ? "No alert" : "Unknown")}
                  </td>
                  <td>
                    {r.ml_latency ?? "—"} / {r.rule_latency ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
