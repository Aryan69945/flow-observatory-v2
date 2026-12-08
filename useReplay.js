import {useEffect, useRef, useState} from 'react'

export function useReplay() {
  const [rows,setRows]=useState([])
  const [state,setState]=useState('Idle')
  const [speed,setSpeed]=useState(1)
  const socket=useRef(null), timer=useRef(null), next=useRef(0)
  function disconnect() {
    clearTimeout(timer.current)
    const old=socket.current
    socket.current=null
    old?.close()
  }
  useEffect(()=>disconnect,[])
  function pause(){disconnect();setState('Paused')}
  function reset(){disconnect();next.current=0;setRows([]);setState('Idle')}
  function resume(attempt=0) {
    disconnect()
    setState(attempt?'Reconnecting':'Connecting')
    const url=new URL('/api/replay',location.href)
    url.protocol=location.protocol==='https:'?'wss:':'ws:'
    url.searchParams.set('start',next.current)
    url.searchParams.set('speed',speed)
    const ws=new WebSocket(url)
    socket.current=ws
    ws.onmessage=({data})=>{
      if(socket.current!==ws)return
      try {
        const v=JSON.parse(data)
        if(v.error)throw new Error(v.error)
        if(v.complete){disconnect();setState('Finished');return}
        if(v.index!==next.current)throw new Error('Replay sequence interrupted')
        next.current++
        attempt=0
        setRows(prev=>[...prev.slice(-119),{...v,clock:v.time.slice(11,16),percent:v.risk==null?null:v.risk*100}])
        setState('Replaying')
      } catch(e){disconnect();setState(e.message)}
    }
    ws.onclose=e=>{
      if(socket.current!==ws)return
      socket.current=null
      if(e.code===1008 || attempt>=3){setState(e.reason||'Connection lost');return}
      setState('Reconnecting')
      timer.current=setTimeout(()=>resume(attempt+1),500*2**attempt)
    }
  }
  return {rows,state,speed,setSpeed,pause,reset,resume}
}
