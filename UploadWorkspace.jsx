import React, { useEffect, useState, useRef } from "react";
import axios from "axios";
import { Radar, UploadCloud, Database, History, LayoutDashboard, Landmark, Waypoints } from "lucide-react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import UploadPlayback from "./UploadPlayback";
import Banking from "./Banking";
const base = "/api/datasets";
const flow = [
  "Flow Duration",
  "Total Fwd Packets",
  "Total Backward Packets",
  "Total Length of Fwd Packets",
  "Total Length of Bwd Packets",
  "SYN Flag Count",
  "ACK Flag Count",
  "Destination Port",
  "Protocol",
];
const minutes = [
  "Flows",
  "Forward packets",
  "Return packets",
  "Forward bytes",
  "Return bytes",
  "SYN flags",
  "ACK flags",
  "Mean duration",
];
const profiles = ["Directional flows v1", "Completed minutes v1"];
function Table({ columns, rows }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j}>{v == null ? "—" : String(v)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Inspection({ doc, onReload }) {
  const [error, err] = useState(""),
    [job, setJob] = useState(null),
    [kind, view] = useState("flows"),
    [offset, page] = useState(0),
    [rows, results] = useState([]),
    [busy, wait] = useState(false);
  const api = base + "/" + doc.id;
  async function action(fn) {
    wait(true);
    err("");
    try {
      await fn();
    } catch (e) {
      err(String(e.response?.data?.detail || e.message));
    } finally {
      wait(false);
    }
  }
  async function open(id) {
    const { data } = await axios.get(api + "/analyses/" + id);
    setJob(data);
    page(0);
    view(data.modes.includes("classification") ? "flows" : "forecasts");
  }
  useEffect(() => {
    if (doc.jobs?.length) action(() => open(doc.jobs[0].id));
  }, []);
  useEffect(() => {
    if (job?.state !== "running") return;
    let active = true;
    const t = setInterval(
      () =>
        axios
          .get(api + "/analyses/" + job.id)
          .then((r) => {
            if (active) setJob(r.data);
          })
          .catch((e) => {
            if (active) err(e.message);
          }),
      1000,
    );
    return () => {
      active = false;
      clearInterval(t);
    };
  }, [job?.id, job?.state]);
  useEffect(() => {
    let active = true;
    results([]);
    if (job?.state === "complete")
      axios
        .get(api + "/analyses/" + job.id + "/" + kind, {
          params: { offset, limit: 50 },
        })
        .then((r) => {
          if (active) results(r.data);
        })
        .catch((e) => {
          if (active) err(e.message);
        });
    return () => {
      active = false;
    };
  }, [job?.id, job?.state, kind, offset]);
  return (
    <>
      <header>Dataset inspection</header>
      <h1>{doc.name}</h1>
      <section className="stats">
        {[
          ["Records", doc.rows],
          ["Columns", doc.columns.length],
          ["Duplicate rows", doc.duplicates],
        ].map(([k, v]) => (
          <article className="stat" key={k}>
            <small>{k}</small>
            <strong>{v.toLocaleString()}</strong>
          </article>
        ))}
      </section>
      <section>
        <h2>Dataset insights</h2>
        <p>
          {(doc.size / 1024).toFixed(1)} KiB · Duplicate records retained.
          Missing cells by column appear in the schema.
        </p>
        {Object.entries(doc.annotations || {}).map(([name, counts]) => (
          <details key={name}>
            <summary>{name} · observed annotations</summary>
            <Table columns={["Value", "Rows (top 20)"]} rows={counts} />
          </details>
        ))}
        <details>
          <summary>Schema and missing values</summary>
          <Table
            columns={["Field", "Source type", "Missing"]}
            rows={doc.columns.map((c, i) => [
              c,
              doc.types[i],
              doc.missing[c] || 0,
            ])}
          />
        </details>
        <details>
          <summary>Preview first {doc.preview.length} rows</summary>
          <Table columns={doc.columns} rows={doc.preview} />
        </details>
      </section>
      <section>
        <h2>Analysis</h2>
        {!doc.config.confirmed && <p role="status">Automatic setup is incomplete. Upload a file with the standard project columns and units to run analysis.</p>}
        {doc.quality && (
          <>
            <p>
              {doc.quality.eligible_flows != null &&
                doc.quality.eligible_flows + " valid flow rows · "}
              {doc.quality.eligible_windows != null &&
                doc.quality.eligible_windows + " eligible forecast origins · "}
              {doc.quality.coverage?.join(" to ")}{" "}
              {doc.quality.forecast_warning}
            </p>
            {Object.keys(doc.quality.invalid_fields || {}).length > 0 && (
              <Table
                columns={["Mapped field", "Invalid values"]}
                rows={Object.entries(doc.quality.invalid_fields)}
              />
            )}
          </>
        )}
        {Object.entries(doc.compatibility).map(([k, v]) => (
          <p key={k}>
            <b>
              {k === "forecasting"
                ? "Attack risk forecast"
                : "Current flow classification"}
            </b>{" "}
            ·{" "}
            {v.length
              ? v.join(" · ")
              : "Eligible for row validation and inference"}
          </p>
        ))}
        <div className="controls">
          {[
            ["Classify flows", ["classification"]],
            ["Forecast risk", ["forecasting"]],
            ["Run both", ["classification", "forecasting"]],
          ].map(([k, m]) => (
            <button
              key={k}
              disabled={
                busy ||
                job?.state === "running" ||
                m.some((x) => doc.compatibility[x].length)
              }
              onClick={() =>
                action(async () => {
                  let r = await axios.post(api + "/analyses", { modes: m });
                  await open(r.data.id);
                  await onReload();
                })
              }
            >
              {k}
            </button>
          ))}
        </div>
        {doc.jobs?.length > 0 && (
          <label>
            Stored analysis{" "}
            <select
              value={job?.id || ""}
              onChange={(e) => action(() => open(e.target.value))}
            >
              {doc.jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.id.slice(0, 12)}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>
      {error && <p role="alert">{error}</p>}
      {job && (
        <section>
          <h2>Analysis results</h2>
          <p>
            {job.state} {job.error}
          </p>
          {job.summary && (
            <>
              {Object.keys(job.summary.invalid_fields || {}).length > 0 && (
                <details>
                  <summary>Invalid mapped values</summary>
                  <Table
                    columns={["Field", "Invalid rows"]}
                    rows={Object.entries(job.summary.invalid_fields)}
                  />
                </details>
              )}
              <p>
                {Object.entries(job.summary.classes)
                  .map(([k, v]) => k + " " + v.toLocaleString())
                  .join(" · ")}{" "}
                {job.modes.includes("classification") &&
                  " · " +
                    (doc.rows - job.summary.excluded) +
                    " of " +
                    doc.rows +
                    " flows classified · " +
                    job.summary.excluded +
                    " excluded"}
              </p>
              {job.modes.includes("forecasting") && (
                <p>
                  {job.summary.forecasts} forecasts ·{" "}
                  {job.summary.invalid_minutes} invalid bins ·{" "}
                  {job.summary.coverage?.join(" to ")}{" "}
                  {job.summary.forecast_warning}
                </p>
              )}
              {job.modes.includes("classification") && (
                <div className="stats">
                  {[
                    ["Benign", job.summary.classes.BENIGN || 0],
                    [
                      "Suspicious",
                      doc.rows -
                        job.summary.excluded -
                        (job.summary.classes.BENIGN || 0),
                    ],
                    ["Excluded", job.summary.excluded],
                  ].map(([k, v]) => (
                    <article key={k} className="stat">
                      <small>{k}</small>
                      <strong>{v.toLocaleString()}</strong>
                    </article>
                  ))}
                </div>
              )}
              <div className="controls">
                {job.modes.map((m) => (
                  <button
                    key={m}
                    onClick={() => {
                      view(m === "classification" ? "flows" : "forecasts");
                      page(0);
                    }}
                  >
                    {m}
                  </button>
                ))}
              </div>
              {kind === "forecasts" && rows.length > 0 && (
                <div className="chart">
                  <ResponsiveContainer>
                    <LineChart data={rows}>
                      <XAxis
                        dataKey="issue"
                        tickFormatter={(x) => x.slice(11, 16)}
                      />
                      <YAxis domain={[0, 1]} />
                      <Tooltip />
                      <Line
                        name="Saved attack risk"
                        dataKey="risk"
                        stroke="#59dfc3"
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
              {kind === "forecasts" && rows.length > 0 && (
                <>
                  <h2>Completed flows at forecast issue</h2>
                  <div className="chart">
                    <ResponsiveContainer>
                      <LineChart data={rows}>
                        <XAxis
                          dataKey="issue"
                          tickFormatter={(x) => x.slice(11, 16)}
                        />
                        <YAxis />
                        <Tooltip />
                        <Line dataKey="flows" stroke="#72a9ff" dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
              <p>
                {kind === "flows"
                  ? "Detector confidence is uncalibrated. The detector recognises BENIGN, DoS GoldenEye, DoS Hulk, DoS Slowhttptest, DoS slowloris, FTP-Patator, SSH-Patator and Heartbleed."
                  : "Scores are uncalibrated. Each saved row lists its issue time, original forecast target and observed coverage. Friday benchmark performance limits early-warning claims."}
              </p>
              {rows.length ? (
                <Table
                  columns={Object.keys(rows[0])}
                  rows={rows.map(Object.values)}
                />
              ) : (
                <p>No rows on this page.</p>
              )}
              <div className="controls">
                <button disabled={!offset} onClick={() => page(offset - 50)}>
                  Previous
                </button>
                <span>Offset {offset}</span>
                <button
                  disabled={rows.length < 50}
                  onClick={() => page(offset + 50)}
                >
                  Next
                </button>
              </div>
            </>
          )}
        </section>
      )}
    </>
  );
}
export default function Workspace() {
  const [tab, go] = useState("Overview"),
    [list, library] = useState([]),
    [doc, select] = useState(null),
    [error, err] = useState(""),
    [progress, progressTo] = useState(null);
  const file = useRef();
  async function refresh() {
    library((await axios.get(base)).data);
  }
  useEffect(() => {
    let alive = true,
      timer;
    async function load() {
      try {
        const r = await axios.get(base);
        if (alive) {
          library(r.data);
          err("");
        }
      } catch (e) {
        if (alive) {
          err("Waiting for the local dataset service");
          timer = setTimeout(load, 2000);
        }
      }
    }
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, []);
  const [playbackId, setPlaybackId] = useState("");
  async function show(id) {
    setPlaybackId(id);
    const url = base + "/" + id;
    const dataset = (await axios.get(url)).data;
    const config = dataset.config;
    const required = config.profile === profiles[0] ? flow : minutes;
    const hasClock = Boolean(config.mapping["Completed minute"]);
    const exactProfile = required.every(field => config.mapping[field] === field);
    const ambiguous = [["minute", "Completed minute"], ["session", "Capture session"]]
      .some(names => names.every(name => dataset.columns.includes(name)));
    if (!dataset.quality && !config.confirmed && exactProfile && !ambiguous &&
        (config.profile === profiles[0] || hasClock)) {
      try {
        const validated = await axios.put(url + "/profile", {
          ...config, confirmed: true, coverage: hasClock,
        });
        Object.assign(dataset, validated.data);
      } catch (e) {
        err("Automatic mapping could not be validated. " + String(e.response?.data?.detail || e.message));
      }
    }
    select(dataset);
    go("Inspect dataset");
  }
  async function act(fn) {
    err("");
    try {
      await fn();
    } catch (e) {
      err(String(e.response?.data?.detail || e.message));
    }
  }
  async function upload(f) {
    if (!f || progress !== null) return;
    progressTo(0);
    await act(async () => {
      const r = await axios.post(base, f, {
        params: { name: f.name },
        headers: { "Content-Type": "application/octet-stream" },
        onUploadProgress: (e) =>
          progressTo(Math.round((100 * e.loaded) / f.size)),
      });
      await refresh();
      await show(r.data.id);
    });
    progressTo(null);
    if (file.current) file.current.value = "";
  }
  return (
    <div className="layout">
      <aside>
        <div className="brand">
          <Radar /> Flow Observatory
        </div>
        <small>WORKSPACE</small>
        <nav>
          {[
            ["Overview", LayoutDashboard],
            ["Upload dataset", UploadCloud],
            ["Datasets", Database],
            ["Custom Data Simulation", History],
            ["Banking API", Database],
          ].map(([k, Icon]) => (
            <button
              key={k}
              aria-current={tab === k ? "page" : undefined}
              className={tab === k ? "active" : ""}
              onClick={() => {
                go(k);
                err("");
              }}
            >
              <Icon size={18} />
              {k}
            </button>
          ))}
        </nav>
        <footer>Local analysis workspace</footer>
      </aside>
      <main>
        {error && <section role="alert">{error}</section>}
        {tab === "Overview" && (
          <article className="project-intro" aria-labelledby="intro-title">
            <header className="intro-hero">
              <div className="intro-copy">
                <h1 id="intro-title">Flow Observatory</h1>
                <p className="intro-lead">What can traffic tell us about an attack, and how early can we see it coming?</p>
                <p>Explore that question by replaying recorded network traffic and watching a local bank respond to live requests.</p>
              </div>
              <div className="intro-scope" aria-hidden="true" />
            </header>
            <div className="intro-chapters">
              <section>
                <Waypoints aria-hidden="true" size={24} />
                <h2>Learning from recorded traffic</h2>
                <p>A network flow records how long two endpoints communicated and how many packets and bytes travelled each way.</p>
                <p>In <strong>Custom Data Simulation</strong>, replay a recording minute by minute. Models trained on CICIDS2017 flag individual flows and use ten completed minutes of traffic to forecast attack activity.</p>
              </section>
              <section>
                <Landmark aria-hidden="true" size={24} />
                <h2>Watching the demo bank</h2>
                <p>A balance check and a rejected sign-in both appear in the live request history. Successful requests can keep even a busy session at its baseline.</p>
                <p>In <strong>Banking API</strong>, watch the activity index rise as sign-in, registration or quota rejections repeat within ten seconds.</p>
              </section>
            </div>
          </article>
        )}
        {tab === "Upload dataset" && (
          <>
            <header>Network traffic analysis</header>
            <h1>Upload dataset</h1>
            <section
              className="dropzone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                upload(e.dataTransfer.files[0]);
              }}
            >
              <UploadCloud size={38} />
              <h2>Drop a traffic dataset here</h2>
              <p>CSV or Parquet · Up to 64 MiB · Two million rows</p>
              <input
                hidden
                type="file"
                ref={file}
                accept=".csv,.parquet"
                onChange={(e) => upload(e.target.files[0])}
              />
              <button
                disabled={progress !== null}
                onClick={() => file.current.click()}
              >
                Choose file
              </button>
              {progress !== null && (
                <p role="status">
                  {progress < 100
                    ? "Uploading " + progress + "%"
                    : "Inspecting file…"}
                </p>
              )}
            </section>
            <p>
              Project-format files are mapped automatically using microsecond durations
              and completed UTC minutes.
            </p>
          </>
        )}
        {tab === "Datasets" && (
          <>
            <header>Local library</header>
            <h1>Datasets</h1>
            <section>
              {!list.length && <p>No uploaded datasets yet.</p>}
              {list.map((d) => (
                <div className="line" key={d.id}>
                  <button onClick={() => act(() => show(d.id))}>
                    {d.name}
                  </button>
                  <span>{(d.size / 1024).toFixed(1)} KiB</span>
                  <button
                    onClick={() =>
                      act(async () => {
                        if (
                          window.confirm(
                            "Delete this dataset and its analyses?",
                          )
                        ) {
                          await axios.delete(base + "/" + d.id);
                          await refresh();
                        }
                      })
                    }
                  >
                    Delete
                  </button>
                </div>
              ))}
            </section>
          </>
        )}
        {tab === "Inspect dataset" && doc && (
          <><button onClick={()=>go("Custom Data Simulation")}>Open Custom Data Simulation for this dataset</button><Inspection key={doc.id} doc={doc} onReload={() => show(doc.id)} /></>
        )}
        {tab === "Custom Data Simulation" && (
          <UploadPlayback
            list={list}
            selected={playbackId}
            select={setPlaybackId}
            inspect={(id) => act(() => show(id))}
          />
        )}
        {tab === "Banking API" && <><header>Application telemetry</header><h1>Banking API</h1><Banking /></>}
      </main>
    </div>
  );
}

