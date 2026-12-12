import React, {useEffect, useState} from 'react'
import SiteRisk, {appendRisk} from './SiteRisk.jsx'
import {activityRisk} from './websiteRisk.js'

function RequestHistory({actors, connected}) {
  const rows = Object.entries(actors ?? {})
    .flatMap(([actor, events]) => events.map(({id, ended, method, route}) =>
      ({id, ended, method, route, actor})))
    .sort((a, b) => b.ended - a.ended || b.id - a.id)
    .slice(0, 20)

  return <section aria-labelledby="bank-request-history">
    <h2 id="bank-request-history">Recent bank API requests</h2>
    {!connected && <p>Waiting for the live request feed.</p>}
    {connected && !rows.length && <p>Waiting for the first bank API request.</p>}
    {rows.length > 0 && <div className="scroll"><table aria-label="Latest bank API requests">
      <thead><tr><th>Time</th><th>Request</th><th>Actor</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.id}>
        <td>{new Date(row.ended * 1000).toLocaleTimeString()}</td>
        <td><code>{row.method} {row.route}</code></td>
        <td>{row.actor === 'anonymous-local' ? 'Anonymous' : row.actor}</td>
      </tr>)}</tbody>
    </table></div>}
  </section>
}

export default function Banking() {
  const [data, setData] = useState(null)
  const [status, setStatus] = useState('Connecting')
  const [activityPoints, setActivityPoints] = useState([])

  useEffect(() => {
    let ws, timer, closed = false
    function connect() {
      ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/bank-monitor/ws')
      ws.onmessage = event => {
        if (closed) return
        const snapshot = JSON.parse(event.data)
        setStatus('Connected')
        setData(snapshot)
        const activityPoint = activityRisk(snapshot, Date.now() / 1000)
        setActivityPoints(previous => appendRisk(previous, activityPoint))
      }
      ws.onclose = () => {
        if (closed) return
        setStatus('Disconnected · retrying')
        timer = setTimeout(connect, 2000)
      }
    }
    connect()
    return () => { closed = true; clearTimeout(timer); ws.close() }
  }, [])

  return <>
    <section><h2>Banking activity</h2>
      <p>{status} · {data?.processed ?? 0} requests processed · {data?.backlog ?? 0} queued</p>
      {data?.error && <p role="alert">{data.error}</p>}
      <a href="http://127.0.0.1:8011" target="_blank" rel="noreferrer">Open demo bank ↗</a>
    </section>
    <SiteRisk points={activityPoints} connected={status === 'Connected'}/>
    <RequestHistory actors={data?.actors} connected={status === 'Connected' && !data?.error}/>
  </>
}
