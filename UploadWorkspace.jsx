import React, { useEffect, useState, useRef } from "react";
import axios from "axios";
import { Radar, UploadCloud, Database, History } from "lucide-react";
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
  const [cfg, set] = useState(doc.config),
    [error, err] = useState(""),
    [job, setJob] = useState(null),
    [kind, view] = useState("flows"),
    [offset, page] = useState(0),
    [rows, results] = useState([]),
    [busy, wait] = useState(false);
  const api = base + "/" + doc.id;
  const fields = [
    ...(cfg.profile === profiles[0] ? flow : minutes),
    "Completed minute",
    "Capture session",
  ];
  const dirty = JSON.stringify(cfg) !== JSON.stringify(doc.config);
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
        <h2>Feature contract</h2>
        <div className="controls">
          <label>
            Profile{" "}
            <select
              value={cfg.profile}
              onChange={(e) =>
                set({
                  ...cfg,
                  profile: e.target.value,
                  clock_mode: "minute_end",
                  mapping: {},
                  confirmed: false,
                  coverage: false,
                })
              }
            >
              {profiles.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <label>
            Duration unit{" "}
            <select
              value={cfg.duration_unit}
              onChange={(e) =>
                set({ ...cfg, duration_unit: e.target.value, confirmed: false })
              }
            >
              <option>us</option>
              <option>ms</option>
            </select>
          </label>
        </div>
        {cfg.profile === profiles[0] && (
          <label>
            Timestamp meaning{" "}
            <select
              value={cfg.clock_mode || "minute_end"}
              onChange={(e) =>
                set({ ...cfg, clock_mode: e.target.value, coverage: false })
              }
            >
              <option value="minute_end">Completed minute boundary</option>
              <option value="flow_available">
                Exact feature availability time (UTC)
              </option>
            </select>
          </label>
        )}
        <div className="mapgrid">
          {fields.map((f) => (
            <label key={f}>
              {f}
              <select
                value={cfg.mapping[f] || ""}
                onChange={(e) => {
                  const m = { ...cfg.mapping };
                  if (e.target.value) m[f] = e.target.value;
                  else delete m[f];
                  set({ ...cfg, mapping: m, confirmed: false });
                }}
              >
                <option value="">Unmapped</option>
                {doc.columns.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
          ))}
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={cfg.confirmed}
            onChange={(e) => set({ ...cfg, confirmed: e.target.checked })}
          />{" "}
          I confirm CICFlowMeter-compatible units and definitions. Forward
          follows the initiating direction. Bytes are directional transport
          payload totals. Flow SYN and ACK indicate flags on the first packet
          only. Minute signals are sums except arithmetic mean duration.
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={cfg.coverage}
            onChange={(e) => set({ ...cfg, coverage: e.target.checked })}
          />{" "}
          I confirm complete observation for each supplied minute and the
          selected UTC timestamp meaning. Aggregate timestamps mark completed
          minute ends. Separate capture sessions have distinct IDs or this file
          contains one continuous session.
        </label>
        <button
          disabled={busy}
          onClick={() =>
            action(async () => {
              const r = await axios.put(api + "/profile", cfg);
              set(r.data.config);
              await onReload();
            })
          }
        >
          Validate and save mapping
        </button>
      </section>
      <section>
        <h2>Analysis</h2>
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
                ? "Five-minute risk"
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
                dirty ||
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
                        name="Five-minute risk"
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
                  : "Uncalibrated risk at issue time + five minutes. Target coverage describes available traffic observations. Friday benchmark performance limits early-warning claims."}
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
  const [tab, go] = useState("Upload dataset"),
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
    select((await axios.get(base + "/" + id)).data);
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
            ["Upload dataset", UploadCloud],
            ["Datasets", Database],
            ["Live simulation", History],
            ["Banking API", Database],
          ].map(([k, Icon]) => (
            <button
              key={k}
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
              Inspect the schema, confirm the exporter conventions and run the
              compatible models.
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
          <><button onClick={()=>go("Live simulation")}>Open live simulation for this dataset</button><Inspection key={doc.id} doc={doc} onReload={() => show(doc.id)} /></>
        )}
        {tab === "Live simulation" && (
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

