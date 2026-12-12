import React, { useEffect, useState } from "react";
import axios from "axios";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";

const pageSize = 100;
const issueTime = (s) => s?.replace("T", " ").slice(0, 16);
const replayTime = (minute, offset) =>
  issueTime(new Date(Date.parse(minute.replace(/Z$/, "") + "Z") + offset * 60_000).toISOString());
function AnalysisView({ id, forecast, inspect }) {
  const base = "/api/datasets/" + id;
  const [doc, update] = useState(null),
    [jid, choose] = useState(""),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    let timer;
    async function load() {
      try {
        const d = (await axios.get(base)).data;
        if (!active) return;
        update(d);
        fail("");
        const jobs = d.jobs.filter(
          (j) =>
            j.state === "complete" &&
            (!forecast || j.modes.includes("forecasting")),
        );
        choose((old) =>
          jobs.some((j) => j.id === old) ? old : jobs[0]?.id || "",
        );
        if (d.jobs.some((j) => j.state === "running"))
          timer = setTimeout(load, 1000);
      } catch (e) {
        if (active) fail(String(e.response?.data?.detail || e.message));
      }
    }
    load();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [base, forecast, attempt]);
  if (error)
    return (
      <p role="alert">
        {error} <button onClick={() => retry(attempt + 1)}>Retry</button>
      </p>
    );
  if (!doc) return <p>Loading dataset…</p>;
  const jobs = doc.jobs.filter(
    (j) =>
      j.state === "complete" && (!forecast || j.modes.includes("forecasting")),
  );
  return (
    <>
      <div className="controls">
        <button onClick={() => inspect(id)}>
          Inspect dataset and run models
        </button>
        {jobs.length > 0 && (
          <label>
            Saved analysis{" "}
            <select value={jid} onChange={(e) => choose(e.target.value)}>
              {jobs.map((j) => (
                <option value={j.id} key={j.id}>
                  {j.modes.join(" + ")} · {j.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {!jid ? (
        <section>
          <h2>
            {doc.jobs.some((j) => j.state === "running")
              ? "Analysis in progress"
              : "No eligible saved analysis yet"}
          </h2>
          <p>
            {(forecast ? doc.compatibility.forecasting : []).join(" · ") ||
              "Open dataset inspection, confirm the feature contract and time coverage, then select Forecast risk or Run both."}
          </p>
        </section>
      ) : (
        <Timeline
          key={jid + forecast}
          api={base + "/analyses/" + jid}
          forecast={forecast}
        />
      )}
    </>
  );
}

function Timeline({ api, forecast }) {
  const [offset, page] = useState(0),
    [rows, setRows] = useState(null),
    [index, step] = useState(0),
    [playing, play] = useState(false),
    [finished, end] = useState(false),
    [speed, pace] = useState(1),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    fail("");
    setRows(null);
    step(0);
    axios
      .get(api + (forecast ? "/forecasts" : "/replay/minutes"), {
        params: { offset, limit: pageSize + 1 },
      })
      .then((r) => {
        if (active) setRows(r.data);
      })
      .catch((e) => {
        if (active) {
          play(false);
          fail(String(e.response?.data?.detail || e.message));
        }
      });
    return () => {
      active = false;
    };
  }, [api, forecast, offset, attempt]);
  useEffect(() => {
    if (!playing || !rows?.length) return;
    const t = setTimeout(() => {
      if (index + 1 < Math.min(pageSize, rows.length)) step(index + 1);
      else if (rows.length > pageSize) {
        setRows(null);
        page(offset + pageSize);
      } else {
        play(false);
        end(true);
      }
    }, 1000 / speed);
    return () => clearTimeout(t);
  }, [playing, rows, index, speed, offset]);
  if (error)
    return (
      <section role="alert">
        {error} <button onClick={() => retry(attempt + 1)}>Retry</button>
      </section>
    );
  if (!rows) return <p>Loading recorded results…</p>;
  if (!rows.length)
    return (
      <p>No eligible {forecast ? "forecasts" : "minutes"} in this analysis.</p>
    );
  const r = rows[index],
    visible = rows.slice(0, forecast ? pageSize : index + 1);
  function reset() {
    play(false);
    end(false);
    page(0);
    step(0);
  }
  return (
    <section>
      {forecast ? (
        <h2>Saved attack risk</h2>
      ) : (
        <>
          <div className="controls">
            <button disabled={finished} onClick={() => play(!playing)}>
              {playing ? "Pause" : index || offset ? "Resume" : "Play"}
            </button>
            <button onClick={reset}>Reset</button>
            <label>
              Speed{" "}
              <select value={speed} onChange={(e) => pace(+e.target.value)}>
                {[1, 2, 4, 8].map((s) => (
                  <option key={s} value={s}>
                    {s}×
                  </option>
                ))}
              </select>
            </label>
            <span>
              {finished
                ? "Replay complete"
                : "Recorded minute " + (offset + index + 1)}
            </span>
          </div>
          <h2>
            {issueTime(r.minute)} · {r.session}
          </h2>
          <div className="stats">
            {[
              ["Completed flows", r.flows],
              ["Detected flows", r.detected],
              [
                "Attack risk at +1 minute",
                r.risk == null ? null : (r.risk * 100).toFixed(1) + "%",
              ],
            ].map(([k, v]) => (
              <article className="stat" key={k}>
                <small>{k}</small>
                <strong>{v ?? "—"}</strong>
              </article>
            ))}
          </div>
          <section aria-label="Forecast window">
            <h2>10-minute forecast window</h2>
            {r.risk != null
              ? <p>Completed minute bins ending {replayTime(r.minute, -9)} through {issueTime(r.minute)} supply the model inputs.</p>
              : <p>A forecast requires ten consecutive valid completed minutes in this session and a saved forecasting analysis.</p>}
            <small>+1 minute is the replay display horizon. The percentage comes from the original saved analysis and is uncalibrated.</small>
          </section>
          <p>
            {r.target
              ? "Replay time at +1 minute: " + replayTime(r.minute, 1)
              : "No forecast issued for this minute."}{" "}
            {r.classified == null
              ? "Flow classification unavailable for this analysis."
              : r.classified + " flows classified."}
          </p>
        </>
      )}
      <div className="chart">
        <ResponsiveContainer>
          <LineChart data={visible}>
            <XAxis
              dataKey={forecast ? "issue" : "minute"}
              tickFormatter={(s) => s.slice(11, 16)}
            />
            <YAxis domain={forecast ? [0, 1] : [0, "auto"]} />
            <Tooltip />
            <Line
              type="stepAfter"
              dataKey={forecast ? "risk" : "flows"}
              stroke="#59dfc3"
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {forecast ? (
        <>
          <p>
            Uncalibrated forecast scores use the ten completed minutes ending at
            each issue time. Elevated risk starts at 0.10.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Session",
                    "Issued",
                    "Target",
                    "Risk score",
                    "Elevated",
                    "Target coverage",
                  ].map((s) => (
                    <th key={s}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((v) => (
                  <tr key={v.session + v.issue}>
                    <td>{v.session}</td>
                    <td>{issueTime(v.issue)}</td>
                    <td>{issueTime(v.target)}</td>
                    <td>{(100 * v.risk).toFixed(1)}%</td>
                    <td>{v.alert ? "Yes" : "No"}</td>
                    <td>{v.target_observed ? "Observed" : "Unobserved"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button disabled={!offset} onClick={() => page(offset - pageSize)}>
            Previous
          </button>{" "}
          <button
            disabled={rows.length <= pageSize}
            onClick={() => page(offset + pageSize)}
          >
            Next
          </button>
        </>
      ) : (
        <p>
          Recorded upload replay · Each step advances one observed minute.
          Detected flows are current model classifications.
        </p>
      )}
    </section>
  );
}
export default function UploadPlayback({
  list,
  selected,
  select,
  inspect,
}) {
  const id = list.some((d) => d.id === selected) ? selected : list[0]?.id;
  return (
    <>
      <header>Uploaded traffic</header>
      <h1>Custom Data Simulation</h1>
      {id ? (
        <>
          <label className="controls">
            Dataset{" "}
            <select value={id} onChange={(e) => select(e.target.value)}>
              {list.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} · {d.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <AnalysisView
            key={id}
            id={id}
            forecast={false}
            inspect={inspect}
          />
        </>
      ) : (
        <p>Upload a traffic dataset to begin.</p>
      )}
    </>
  );
}

