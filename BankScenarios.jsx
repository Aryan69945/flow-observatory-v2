import React,{useEffect,useState} from 'react'

const choices={normal:'A · Normal traffic',ddos:'B · DDoS',guessing:'C · FTP brute force',web:'D · Web attacks'}
const n=value=>value.toLocaleString()
const pct=(count,total)=>total?(100*count/total).toFixed(1)+'%':'—'
const stamp=f=>f.time.slice(11,16)

export default function BankScenarios(){
  const [id,choose]=useState('normal'),[frames,setFrames]=useState([]),[index,seek]=useState(0)
  const [playing,play]=useState(false),[error,setError]=useState(''),[retry,refresh]=useState(0)
  useEffect(()=>{
    const ac=new AbortController()
    setFrames([]);seek(0);play(false);setError('')
    fetch('/bank-scenarios/'+id,{signal:ac.signal}).then(async r=>{
      if(!r.ok) throw Error('Bank API returned HTTP '+r.status)
      const data=await r.json()
      if(!ac.signal.aborted)setFrames(data.frames)
    }).catch(e=>{if(!ac.signal.aborted)setError(e.message)})
    return ()=>ac.abort()
  },[id,retry])
  useEffect(()=>{
    if(!playing)return
    if(index>=frames.length-1){play(false);return}
    const timer=setTimeout(()=>seek(index+1),1200)
    return ()=>clearTimeout(timer)
  },[playing,index,frames.length])
  const f=frames[index],first=frames[0]
  const attacks=frames.findIndex(row=>row.flows>row.benign)
  return <section aria-label="CICIDS2017 scenario replay"><h2>Labelled traffic scenarios</h2>
    <p>Replay recorded CICIDS2017 flows. Each step advances one dataset minute. Percentages use recorded labels. Forecasts were computed with the saved network LSTM using ten minutes ending at the displayed minute.</p>
    <label>Scenario <select value={id} onChange={e=>choose(e.target.value)}>{Object.entries(choices).map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></label>
    {error?<p role="alert">{error} <button onClick={()=>refresh(retry+1)}>Retry</button></p>:!f?<p>Loading recording…</p>:<>
      <h3>{f.time.slice(0,10)} · {stamp(f)} · minute {index+1} of {frames.length}</h3>
      <div className="controls"><button onClick={()=>{if(index===frames.length-1)seek(0);play(!playing)}}>{playing?'Pause':'Play'}</button>
        <button disabled={index===frames.length-1} onClick={()=>{play(false);seek(index+1)}}>Next minute</button>
        <button onClick={()=>{play(false);seek(0)}}>Reset</button>
        {attacks>=0&&<button onClick={()=>{play(false);seek(attacks)}}>First labelled attack</button>}
        <label>Minute <input type="range" min="0" max={frames.length-1} value={index} onChange={e=>{play(false);seek(+e.target.value)}}/></label></div>
      <div className="stats"><article className="stat"><small>Benign flows</small><strong>{pct(f.benign,f.flows)}</strong></article>
        <article className="stat"><small>Attack-labelled flows</small><strong>{pct(f.flows-f.benign,f.flows)}</strong></article>
        <article className="stat"><small>Flows this minute</small><strong>{n(f.flows)}</strong></article></div>
      <table><caption>Traffic volume and rates</caption><thead><tr><th>Measurement</th><th>Opening minute</th><th>Current minute</th></tr></thead><tbody>
        {['flows','packets','bytes'].map(key=><tr key={key}><th>{key}</th><td>{n(first[key])}</td><td>{n(f[key])} ({(f[key]/60).toFixed(1)}/s)</td></tr>)}
      </tbody></table>
      {id==='guessing'&&<p>{n(f.login_service_flows)} TCP flows to FTP or SSH service ports this minute. Each flow represents a connection observation; login attempt counts are unavailable.</p>}
      <h3>Recorded categories</h3>{Object.entries(f.labels).map(([label,count])=><div className="line" key={label}><span>{label}</span><b>{n(count)} · {pct(count,f.flows)}</b></div>)}
      <h3>Protocol mix</h3>{[...new Set([...Object.keys(first.protocols),...Object.keys(f.protocols)])].map(key=><div className="line" key={key}><span>{key}</span><b>{pct(first.protocols[key]||0,first.flows)} → {pct(f.protocols[key]||0,f.flows)}</b></div>)}
      <h3>Predicted future network state</h3><p>Each score covers one future minute. The normal, DoS, password-guessing and other-attack states are broader than the recorded labels.</p>
      {f.forecast.map(v=><div key={v.minute} className="line"><span>+{v.minute} min · {v.state}</span><b>{v.score.toFixed(3)}</b></div>)}
    </>}
  </section>
}
