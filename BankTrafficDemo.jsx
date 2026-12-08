import React,{useEffect,useRef,useState} from 'react'
import {liveCases,requestFor} from './bankLiveCases.js'
import {CartesianGrid,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'

const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const seconds=()=>performance.now()/1000

export default function BankTrafficDemo({network,connected,onStart}){
  const [series,setSeries]=useState([])
  const [reference,setReference]=useState(null)
  const [message,setMessage]=useState('')
  const [running,setRunning]=useState(false)
  const [kind,setKind]=useState('normal')
  const [responses,setResponses]=useState({})
  const [observation,setObservation]=useState(null)
  const config=liveCases[kind]
  const sample=useRef(null), task=useRef(null)
  useEffect(()=>()=>task.current?.abort(),[])
  useEffect(()=>{
    const now=seconds()
    const prev=sample.current
    if(!connected || !network || network.error || (prev && (now-prev.last>4 || network.packets<prev.count))){
      sample.current=null
      setSeries([]);setReference(null)
      task.current?.abort()
      return
    }
    if(!prev){sample.current={start:now,last:now,count:network.packets};return}
    prev.last=now
    if(now-prev.start<2)return
    const rate=(network.packets-prev.count)/(now-prev.start)
    sample.current={start:now,last:now,count:network.packets}
    setSeries(old=>[...old.slice(-59),{time:Date.now(),rate}])
  },[network,connected])
  async function readCounters(signal){
    const r=await fetch('/bank-monitor/status',{cache:'no-store',signal})
    if(!r.ok)throw Error('Cannot read capture counters')
    const n=(await r.json()).network
    if(!n?.categories || n.error)throw Error(n?.error||'Capture counters unavailable')
    return n
  }
  async function run(){
    if(task.current || !connected || network?.error)return
    const control=new AbortController()
    task.current=control
    setRunning(true)
    setReference(series.length>=10 ? series.slice(-10).map(p=>p.rate) : null)
    setObservation(null);setResponses({});setMessage("Sending requests…")
    onStart(network)
    try{
      const start=await readCounters(control.signal)
      const identity='demo-'+crypto.randomUUID()
      const counts={}
      for(let i=0;i<config.count;i++){
        control.signal.throwIfAborted()
        const request=requestFor(kind,i,identity)
        const r=await fetch(request.path,{...request.options,cache:'no-store',signal:control.signal})
        await r.arrayBuffer()
        counts[r.status]=(counts[r.status]||0)+1
        setResponses({...counts})
        if(r.status!==request.expected)throw Error('Unexpected HTTP '+r.status)
        setMessage((i+1)+' / '+config.count+' requests completed')
        await pause(config.delay)
      }
      await pause(700)
      const end=await readCounters(control.signal)
      const flows=end.flows-start.flows
      const categories=Object.fromEntries(Object.entries(end.categories).map(([k,v])=>[k,v-(start.categories[k]||0)]).filter(([,v])=>v>0))
      if(end.packets<start.packets || flows<0)throw Error('Capture restarted during the run')
      setObservation({flows,packets:end.packets-start.packets,bytes:end.payload_bytes-start.payload_bytes,categories})
      setMessage('Run complete. The network outlook updates at the next complete minute after warm-up.')
    }catch(e){if(!control.signal.aborted)setMessage(e.message)}
    finally{task.current=null;setRunning(false)}
  }
  const latest=series.at(-1)
  const rank=reference && latest ? reference.filter(value=>value<latest.rate).length*10 : null
  return <div><h3>Live bank traffic</h3>
    <label>Live scenario <select value={kind} disabled={running} onChange={e=>{setKind(e.target.value);setMessage('');setResponses({});setObservation(null)}}>{Object.entries(liveCases).map(([id,c])=><option key={id} value={id}>{c.name}</option>)}</select></label>
    <p>{config.description}</p>
    <button disabled={!connected || running} onClick={run}>Run live scenario</button>
    <p role="status">{message || 'Requests go to Juniper Bank on localhost port 8011.'}</p>
    {Object.entries(responses).map(([status,count])=><span key={status}>HTTP {status} × {count}　</span>)}
    {observation&&<div><p>Capture during run · {observation.packets} TCP packets · {observation.flows} classified flows · {observation.bytes.toLocaleString()} classified-flow payload bytes</p>
      <p>Model classifications · {Object.entries(observation.categories).map(([k,v])=>k+' '+v).join(', ')||'No eligible flows'}{observation.flows>0 && ' · '+(100*(observation.flows-(observation.categories.BENIGN||0))/observation.flows).toFixed(1)+'% predicted attack'}</p>
      <small>Capture includes other concurrent bank traffic. HTTP results describe this client’s requests.</small></div>}
    {latest && <p>{latest.rate.toFixed(1)} packets/s{rank!=null && ' · Above '+rank+'% of the ten pre-demo traffic samples'}</p>}
    <ResponsiveContainer width="100%" height={135}><LineChart data={series}>
      <CartesianGrid stroke="#31414b"/><XAxis dataKey="time" tickFormatter={v=>new Date(v).toLocaleTimeString()} minTickGap={30}/>
      <YAxis width={40}/><Tooltip labelFormatter={v=>new Date(v).toLocaleTimeString()} formatter={v=>Number(v).toFixed(1)}/>
      <Line dataKey="rate" name="Captured packets/s" stroke="#edb55e" strokeWidth={2} dot={false} isAnimationActive={false}/>
    </LineChart></ResponsiveContainer>
  </div>
}
