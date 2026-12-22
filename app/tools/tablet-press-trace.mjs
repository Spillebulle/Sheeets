#!/usr/bin/env node
// Trace presses on the tablet (see tablet.mjs; run its `eval 1` first, which forwards port 9229).
//   node tablet-press-trace.mjs <out.json> "<js run before, or empty>" key:ArrowUp|at:<0..1>,<0..1> [n=4] [gap=2500]
// key:ArrowUp goes up and down in turn.  Read the result with tablet-anatomy.py.
import { writeFileSync } from "node:fs";
const [out, before, what, n="4", gap="2500"]=process.argv.slice(2);
const t=(await (await fetch("http://127.0.0.1:9229/json/list")).json()).find(t=>t.type==="page");
const ws=new WebSocket(t.webSocketDebuggerUrl); await new Promise(o=>ws.onopen=o); ws.onclose=()=>{console.error("closed");process.exit(2)};
let id=0; const w=new Map(), ev=[]; let done;
ws.onmessage=e=>{const m=JSON.parse(e.data); if(m.method==="Tracing.dataCollected") ev.push(...m.params.value); else if(m.method==="Tracing.tracingComplete") done(); else {const f=w.get(m.id); w.delete(m.id); f?.(m);} };
const send=(method,params={})=>new Promise((o,x)=>{w.set(++id,m=>m.error?x(new Error(m.error.message)):o(m.result)); ws.send(JSON.stringify({id,method,params}))});
const ev8=async x=>{const r=await send("Runtime.evaluate",{expression:x,awaitPromise:true,returnByValue:true}); if(r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0,400)); return r.result.value;};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
if(before) console.log("before:",await ev8(before));
const fin=new Promise(o=>done=o);
await send("Tracing.start",{transferMode:"ReportEvents",traceConfig:{recordMode:"recordAsMuchAsPossible",includedCategories:["devtools.timeline","blink.user_timing","cc","viz","input","latencyInfo","benchmark","toplevel","disabled-by-default-devtools.timeline"]}});
await sleep(500);
for(let k=0;k<+n;k++){
  if(what.startsWith("key:")){const key=what.slice(4); const vk={ArrowUp:38,ArrowDown:40,ArrowRight:39}[key]??key.toUpperCase().charCodeAt(0);
    await send("Input.dispatchKeyEvent",{type:"rawKeyDown",key:k%2&&key==="ArrowUp"?"ArrowDown":key,code:k%2&&key==="ArrowUp"?"ArrowDown":key,windowsVirtualKeyCode:k%2&&key==="ArrowUp"?40:vk}); await sleep(50); await send("Input.dispatchKeyEvent",{type:"keyUp",key,code:key,windowsVirtualKeyCode:vk});}
  else {const [x,y]=what.slice(3).split(",").map(Number); const p=await ev8(`({x:innerWidth*${x},y:innerHeight*${y}})`); await send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[p]}); await sleep(60); await send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});}
  await sleep(+gap);
}
await send("Tracing.end"); await fin; writeFileSync(out,JSON.stringify({traceEvents:ev})); console.log("events",ev.length);
process.exit(0);
