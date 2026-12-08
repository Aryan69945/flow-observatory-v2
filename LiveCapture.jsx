import React, { useEffect, useState } from "react";
import axios from "axios";
import {
  BarChart,
  Bar,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import TrafficLab from "./TrafficLab";
const clock = (t) => new Date(t).toLocaleTimeString();
export default function LiveCapture() {
  const [data, set] = useState(null),
    [online, connect] = useState(false),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [adapters, list] = useState([]),
    [adapter, choose] = useState(""),
    [pattern, patternTo] = useState("mixed");
  useEffect(() => {
    let closed = false,
      ws,
      timer;
    function open() {
      ws = new WebSocket(
        location.origin.replace(/^http/, "ws") + "/api/live/ws",
      );
      ws.onmessage = (e) => {
        if (!closed) {
          set(JSON.parse(e.data));
          connect(true);
        }
      };
      ws.onclose = () => {
        if (!closed) {
          connect(false);
          timer = setTimeout(open, 1500);
        }
      };
    }
    open();
    axios
      .get("/api/live/adapters")
      .then((r) => {
        if (!closed) list(r.data);
      })
      .catch(() => {
        if (!closed) fail("Could not load network adapters");
      });
    return () => {
      closed = true;
      clearTimeout(timer);
      ws.close();
    };
  }, []);
  async function post(action, body = null, params = {}) {
    wait(true);
    fail("");
    try {
      set(
        (
          await axios.post("/api/live/" + action, body, {
            params,
            headers: { "X-Flow-Demo": "1" },
            timeout: 15000,
          })
        ).data,
      );
    } catch (e) {
      const detail = e.response?.data?.detail;
      fail(
        typeof detail === "string"
          ? detail
          : "Command failed. Check parameter limits and backend connectivity.",
      );
    } finally {
      wait(false);
    }
  }
  const disabled = !online || busy;
  return (
    <>
      <section>
        <h2>Live traffic capture</h2>
        <p>
          {online ? "Connected" : "Connecting…"} ·{" "}
          {data?.running ? "Capturing on " + data.local_ip : "Capture stopped"}
        </p>
        <div className="controls">
          <label>
            Capture source{" "}
            <select
              disabled={disabled || data?.running}
              value={
                data?.running && data.local_ip !== "127.0.0.1"
                  ? data.interface
                  : adapter
              }
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">Local HTTP demo</option>
              {adapters.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} · {a.ip}
                </option>
              ))}
            </select>
          </label>
          <button
            disabled={disabled || data?.running}
            onClick={() =>
              post("start", null, { adapter_id: adapter || undefined })
            }
          >
            Start capture
          </button>
          <button
            disabled={disabled || !data?.running}
            onClick={() => post("stop")}
          >
            Stop capture
          </button>
        </div>
        <p>
          Loopback monitors the lab port. Wi-Fi and Ethernet observe IPv4 TCP
          and UDP sent or received by this laptop. A switched network generally
          delivers other devices’ unicast traffic only to its destination.
        </p>
        {(error || data?.error || data?.traffic_error) && (
          <p role="alert">{error || data.error || data.traffic_error}</p>
        )}
      </section>
      {data && (
        <>
          <div className="stats">
            {Object.entries({
              packets: "Captured packets",
              completed: "TCP flows ending in FIN",
              classified: "Scored flows",
              benign: "Benign predictions",
              attack: "Attack predictions",
              unclassified: "Unscored flows",
              incomplete: "Incomplete TCP flows",
              test_markers: "Simulation markers",
              capacity_drops: "Flow capacity drops",
            }).map(([key, label]) => (
              <article className="stat" key={key}>
                <small>{label}</small>
                <strong>{data.counts[key] || 0}</strong>
              </article>
            ))}
          </div>
          <section>
            <h2>Packet activity</h2>
            <div className="chart">
              <ResponsiveContainer>
                <BarChart data={data.activity}>
                  <XAxis
                    dataKey="time"
                    tickFormatter={(t) => clock(t * 1000)}
                    minTickGap={45}
                  />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Bar dataKey="packets" fill="#59dfc3" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
          <section>
            <h2>Recent alerts</h2>
            {data.alerts.length ? (
              data.alerts.map((a) => (
                <div className="line" key={a.id}>
                  <span>
                    {clock(a.time)} · {a.severity} · {a.method}
                    <br />
                    {a.peer} → {a.destination} · {a.reason}
                    <br />
                    Flows {a.flows.map((f) => f.slice(0, 8)).join(", ")}
                  </span>
                  <button
                    disabled={disabled || a.reviewed}
                    onClick={() => post("lab/review/" + a.id)}
                  >
                    {a.reviewed ? "Reviewed" : "Mark reviewed"}
                  </button>
                </div>
              ))
            ) : (
              <p>No alert observed.</p>
            )}
          </section>
          <section>
            <h2>Recent flows</h2>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "Time / ID",
                      "Source",
                      "Destination",
                      "Protocol",
                      "Duration (µs)",
                      "Packets fwd / return",
                      "ML prediction",
                      "Score",
                      "Completion",
                    ].map((t) => (
                      <th key={t}>{t}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.events.map((v) => (
                    <tr key={v.id}>
                      <td>
                        {clock(v.time)} · {v.id?.slice(0, 8)}
                      </td>
                      <td>
                        {v.peer}:{v.client}
                      </td>
                      <td>
                        {v.destination}:{v.server}
                      </td>
                      <td>{v.protocol}</td>
                      <td>{v.duration_us}</td>
                      <td>{v.packets?.join(" / ")}</td>
                      <td>{v.category ?? "Unclassified"}</td>
                      <td>{v.score == null ? "—" : v.score.toFixed(3)}</td>
                      <td>{v.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Scores are the forest’s highest class probability estimates,
              uncalibrated on live traffic. Five-minute forecasting requires
              whole-network minute aggregates.
            </p>
          </section>
        </>
      )}
      <TrafficLab data={data} disabled={disabled} post={post} />
      <details>
        <summary>Original local HTTP demonstration</summary>
        <label>
          Pattern{" "}
          <select value={pattern} onChange={(e) => patternTo(e.target.value)}>
            {["ordinary", "repeated", "connections", "mixed"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>{" "}
        <button
          disabled={disabled || data?.receiver || data?.traffic}
          onClick={() => post("generate", null, { mode: pattern })}
        >
          Generate traffic
        </button>{" "}
        <button
          disabled={disabled || !data?.traffic}
          onClick={() => post("stop-traffic")}
        >
          Stop traffic
        </button>
        <p>{data?.requests ?? 0} successful requests</p>
      </details>
    </>
  );
}
