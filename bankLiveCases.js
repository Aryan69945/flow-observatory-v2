export const liveCases = {
  normal: {name:'A · Normal browsing',count:6,delay:900,description:'Six ordinary bank homepage reads.'},
  burst: {name:'B · Traffic burst',count:48,delay:400,description:'48 sequential homepage reads produce a single-client traffic spike. The DDoS recording is available in Scenario replay.'},
  auth: {name:'C · Repeated failed login',count:6,delay:900,description:'Six sign-in requests reuse one synthetic identity and the same invalid credential to demonstrate repeated authentication failures over HTTP.'},
  web: {name:'D · Web input validation',count:9,delay:700,description:'The bank validates a plain reference, a reference containing an apostrophe, and an inert markup string. SQL injection and XSS labels are available in Scenario replay.'}
}

export function requestFor(kind,index,identity){
  const post=(path,body,expected)=>({path,expected,options:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}})
  if(kind==='auth')return post('/bank-demo/login',{name:identity,password:'invalid-demo-value'},401)
  if(kind==='web'){
    const examples=['INV-101',"O'Neil",'<invoice>']
    return post('/bank-demo/check-reference',{reference:examples[index%3]},index%3===0?200:422)
  }
  return {path:'/bank-demo/read',expected:200,options:{}}
}
