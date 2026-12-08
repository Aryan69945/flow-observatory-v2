import React from 'react'

export default function BankNetwork({network,connected}) {
  const rows=network?.outlook || []
  const comparison=network?.evaluation
  return <section aria-label="Bank network forecast">
    <h2>Bank network forecast</h2>
    <p>CICIDS2017 · LSTM state-transition model · Npcap loopback TCP port 8011</p>
    {!network ? <p>Waiting for the network monitor…</p> : network.error ? <p role="alert">{network.error}</p> : <>
      <div className="stats">
        <article className="stat"><small>Captured packets</small><strong>{network.packets}</strong></article>
        <article className="stat"><small>Classified flows</small><strong>{network.flows}</strong></article>
        <article className="stat"><small>Observed minutes</small><strong>{network.minutes} / 10</strong></article>
      </div>
      {network.latest_flow && <p>Latest TCP flow · {network.latest_flow.category || network.latest_flow.reason} · {new Date(network.latest_flow.time).toLocaleTimeString()}</p>}
      {rows.length ? <>
        <h3>Five-minute network outlook</h3>
        <p>Window ending {new Date(network.issued*1000).toLocaleTimeString()} · each row forecasts attack activity in one future minute.</p>
        {rows.map(row=>{
          const [feature,impact]=Object.entries(row.contributions).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]))[0]
          return <div className="line" key={row.minute}><span>+{row.minute} min · {row.state} {row.technique && <a href={'https://attack.mitre.org/techniques/'+row.technique+'/'}>{row.technique}</a>}</span>
            <span>Score {row.score.toFixed(3)} · {feature} {impact>=0?'+':''}{impact.toFixed(3)}</span></div>
        })}
        <p>ATT&CK links identify candidate techniques for the predicted family. Each row shows its largest grouped SHAP contribution relative to the training-average input. Scores are uncalibrated.</p>
      </> : <p>Listening for ten complete one-minute intervals. The first partial minute is skipped. Requests, including Postman calls, contribute when their TCP connections finish.</p>}
      {comparison && <p>Friday benchmark at +5 minutes · world model F1 {comparison.world.f1.toFixed(3)} · logistic regression {comparison.logistic.f1.toFixed(3)} · advance warnings for {comparison.world.warned_onsets}/{comparison.world.onsets} eligible onsets.</p>}
    </>}
  </section>
}
