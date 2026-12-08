import React from 'react'

const cases=[
  ['normal','6 signed-in account and ledger reads'],
  ['busy-normal','48 signed-in account and ledger reads'],
  ['account-denied','6 denied cross-account reads between local demo holders'],
  ['failed-login','8 rejected sign-ins for one synthetic identity'],
  ['capacity','12 statement previews against a quota of 3 per 10 seconds'],
  ['web','9 reference checks with valid and invalid input']
]
const timeLabel=t=>new Date(t*1000).toLocaleTimeString()

export default function ExternalBankTraffic({outcomes,connected}){
  const stamp=outcomes?.time,score=outcomes?.score
  return <section aria-label="External bank requests"><h2>External bank requests</h2>
    <p>Run one command in PowerShell from the project folder. The dashboard listens to requests sent to Juniper Bank on port 8011.</p>
    {cases.map(([cmd,description])=><div className="line" key={cmd}><code>{'.\\bank-traffic.cmd '+cmd}</code><span>{description}</span></div>)}
    <h3>+1 minute · repeated rejection forecast</h3>
    <p>Estimated chance of at least three failed sign-ins or quota rejections in the next 60 seconds, assuming the observed rate continues. This statistical baseline uses actual HTTP outcomes. Its calibration on banking attacks is unknown.</p>
    <div className="stats"><article className="stat"><small>Next 60 seconds</small><strong>{!connected||score==null?'—':(100*score).toFixed(1)+'%'}</strong></article>
      <article className="stat"><small>Observed API requests · last 60 s</small><strong>{outcomes?.requests??'—'}</strong></article></div>
    <p>{!connected?'Monitor disconnected':!outcomes?'Waiting for the monitor':outcomes.requests===0?'Waiting for a banking API request':'Latest sample '+timeLabel(stamp)} · Login 401s {outcomes?.login??'—'} · Quota 429s {outcomes?.limited??'—'} · Input 422s {outcomes?.invalid??'—'}</p>
  </section>
}
