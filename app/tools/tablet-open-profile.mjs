#!/usr/bin/env node
// CPU profile of opening a route from the library on the tablet, and the frame gaps over 150 ms:
//   node tablet-open-profile.mjs "#/piece/<id>/check" 8000 <out.json>
import { writeFileSync } from "node:fs";
const [route, ms="7000", out]=process.argv.slice(2);
const t=(await (await fetch("http://127.0.0.1:9229/json/list")).json()).find(t=>t.type==="page");
const ws=new WebSocket(t.webSocketDebuggerUrl); await new Promise(o=>ws.onopen=o); ws.onclose=()=>process.exit(2);
let id=0; const w=new Map(); ws.onmessage=e=>{const m=JSON.parse(e.data); w.get(m.id)?.(m); w.delete(m.id)};
const send=(method,params={})=>new Promise((o,x)=>{w.set(++id,m=>m.error?x(new Error(m.error.message)):o(m.result)); ws.send(JSON.stringify({id,method,params}))});
const ev=async x=>(await send("Runtime.evaluate",{expression:x,awaitPromise:true,returnByValue:true})).result.value;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
await ev("location.hash='#/library'"); await sleep(4000);
await send("Profiler.enable"); await send("Profiler.setSamplingInterval",{interval:1000}); await send("Profiler.start");
await ev(`window.__gg=[];(()=>{let p=0;const f=t=>{if(p&&t-p>150)__gg.push(Math.round(t-p));p=t;requestAnimationFrame(f)};requestAnimationFrame(f)})();location.hash=${JSON.stringify(route)}`); await sleep(+ms);
const {profile}=await send("Profiler.stop"); console.log("gaps",await ev("JSON.stringify(__gg)")); writeFileSync(out,JSON.stringify(profile));
const n=new Map(profile.nodes.map(x=>[x.id,x])), par=new Map(); for(const x of profile.nodes) for(const c of x.children??[]) par.set(c,x.id);
const self=new Map(), tot=new Map(); profile.samples.forEach((s,i)=>{const d=profile.timeDeltas[i]/1000; const key=x=>`${x.callFrame.functionName||"(anon)"} ${x.callFrame.url.split("/").pop()}:${x.callFrame.lineNumber+1}:${x.callFrame.columnNumber+1}`;
  self.set(key(n.get(s)),(self.get(key(n.get(s)))??0)+d); const seen=new Set(); for(let y=s;y;y=par.get(y)){const k=key(n.get(y)); if(!seen.has(k)){seen.add(k); tot.set(k,(tot.get(k)??0)+d);}}});
const top=(m,c)=>[...m].sort((a,b)=>b[1]-a[1]).slice(0,c).forEach(([k,v])=>console.log(Math.round(v),k));
console.log("-- self"); top(self,14); console.log("-- total"); top(tot,28);
process.exit(0);
