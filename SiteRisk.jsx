import React from 'react'
import {CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from 'recharts'

import {historySeconds as windowSeconds} from './websiteRisk.js'
export const timeLabel = seconds => new Date(seconds * 1000).toLocaleTimeString([], {hour12:false})

export function appendRisk(points, point) {
  const recent = points.filter(p => p.time > point.time - windowSeconds && p.time < point.time)
  if (recent.length && point.time - recent.at(-1).time > 2)
    recent.push({time:point.time - 1, risk:null, driver:null})
  return [...recent, point]
}

export default function SiteRisk({points, connected}) {
  const last = points.at(-1)
  const probability = connected ? last?.rejectionProbability : null
  const end = last?.time ?? Math.floor(Date.now()/1000)
  return <section aria-label="Website risk trend">
    <h2>Website risk</h2>
    <div className="stats"><article className="stat"><small>Current risk index</small>
      <strong>{connected ? last?.risk?.toFixed(3) ?? '—' : '—'}</strong></article></div>
    <p>{!connected ? 'Waiting for the live feed' : last?.driver ? 'Strongest signal · '+last.driver : 'Waiting for recent requests or a network forecast'}</p>
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={points} margin={{left:0,right:20,top:10,bottom:4}}>
        <CartesianGrid stroke="#31414b" strokeDasharray="3 5"/>
        <XAxis type="number" dataKey="time" domain={[end-windowSeconds,end]} tickFormatter={timeLabel} minTickGap={30} stroke="#aab7bd" fontSize={11}/>
        <YAxis domain={[0,1]} ticks={[0,.25,.5,.75,1]} width={38} stroke="#aab7bd" fontSize={11}/>
        <Tooltip labelFormatter={timeLabel} formatter={(value, name, item)=>[Number(value).toFixed(3),item.payload.driver || name]} contentStyle={{background:'#12232c',borderColor:'#35505a'}}/>
        <Line dataKey="risk" name="Website risk" type="stepAfter" stroke="#53dec6" strokeWidth={3} dot={false} isAnimationActive={false}/>
      </LineChart>
    </ResponsiveContainer>
    <div className="stats"><article className="stat">
      <small>+1 minute · repeated rejection probability</small>
      <strong>{Number.isFinite(probability) ? (100 * probability).toFixed(1) + '%' : '—'}</strong>
    </article></div>
    <small>{!Number.isFinite(probability) && 'Awaiting current request data. '}Estimated chance of three or more failed sign-ins or quota rejections in the next 60 seconds if the recent rate continues.</small>
  </section>
}
