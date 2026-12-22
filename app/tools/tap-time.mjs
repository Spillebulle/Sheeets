#!/usr/bin/env node
// Taps outside Edit on the owner's tablet, with Android's own touches: sorting and unfolding in the library, page turns and mode
// changes in Play.  From the lift of the finger to the end of the first frame with a change in it.  A beta build, started with
// tablet.mjs; opens the made-up measuring piece and writes nothing.
//   ADB=<adb> SHEEETS_TABLET=<ip:port> node app/tools/tap-time.mjs [rounds=5] [status bar height in the library, device px=60]
import {execFileSync} from "node:child_process";
const PIECE="mxdwmiwf031og0v1",rounds=+(process.argv[2]??5);
const t=(await (await fetch("http://127.0.0.1:9229/json/list")).json()).find(t=>t.type==="page");
const ws=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>ws.onopen=r);let id=0;const w=new Map();
ws.onmessage=e=>{const m=JSON.parse(e.data);w.get(m.id)?.(m)};
const ev=async x=>{const m=await new Promise(r=>{w.set(++id,r);ws.send(JSON.stringify({id,method:"Runtime.evaluate",params:{expression:x,returnByValue:true,awaitPromise:true}}))});if(m.result?.exceptionDetails)throw new Error(m.result.exceptionDetails.exception?.description);return m.result.result.value};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
await ev(`(()=>{if(window.__tap)return 1;const o=window.__tap={};let changed=0;
 new MutationObserver(l=>{changed+=l.length}).observe(document,{subtree:true,childList:true,attributes:true,characterData:true});
 const arm=e=>{const at=performance.now();o[e.type]={at:e.timeStamp,run:at};const n=e.type;const tick=()=>{const c=new MessageChannel();c.port1.onmessage=()=>{const now=performance.now();(o[n].frames??=[]).push([Math.round(now-o[n].at),changed,document.getAnimations().filter(a=>a.playState==="running").length]);};c.port2.postMessage(0);if((o[n].k=(o[n].k??0)+1)<12)requestAnimationFrame(tick)};requestAnimationFrame(tick)};
 for(const k of ["pointerdown","pointerup","click"])addEventListener(k,e=>{if(k==="pointerdown"){changed=0;delete o.pointerup;delete o.click}else if(k==="pointerup"){o.pressed=changed;changed=0}arm(e)},true);
 return 1})()`);
const adb=(...a)=>execFileSync(process.env.ADB,["-s",process.env.SHEEETS_TABLET,...a],{encoding:"utf8"});
const find=(how)=>ev(`(()=>{const w=${JSON.stringify(how)};const l=w.css?[...document.querySelectorAll(w.css)]:[...document.querySelectorAll("button,a")].filter(b=>b.textContent.trim()===w.name||(b.getAttribute("aria-label")||"").startsWith(w.name));for(const b of l){const r=b.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,h=document.elementFromPoint(x,y);if(h&&(b.contains(h)||h.contains(b)))return [x,y]}return null})()`);
const all={};
async function tap(what,how,off){
  const at=how.at??await find(how);if(!at){console.log("not found:",what);return}
  const top=await ev("Math.round((screen.height-innerHeight)*devicePixelRatio)");
  const before=await ev("location.hash");
  adb("shell",`input swipe ${Math.round(at[0]*1.5)} ${Math.round(at[1]*1.5)+off} ${Math.round(at[0]*1.5)} ${Math.round(at[1]*1.5)+off} 80`);
  await sleep(1400);
  const r=await ev("JSON.stringify(__tap)").then(JSON.parse),after=await ev("location.hash");
  const c=r.click,up=r.pointerup;if(!up){console.log("no touch:",what);return}
  const late=c?c.at-up.at:0,frames=(c??up).frames??[],first=frames.find(f=>f[1]>0||f[2]>0);
  (all[what]??=[]).push({lift:first?Math.round(first[0]+(c?c.run-up.at-(c.run-c.at):0)):null,tapwait:c?Math.round(c.run-up.at):0,pressed:r.pressed>0,hash:before!==after});
}
const lib=process.argv[3]?+process.argv[3]:60;
await ev(`location.hash="#/";1`);await sleep(4000);
for(let k=0;k<rounds;k++){for(const n of [1,2,3])await tap("sort the library",{css:`.seg button:nth-child(${n})`},lib);await tap("unfold a row",{css:"[data-piece] .fold"},lib);await tap("fold a row",{css:"[data-piece] .fold"},lib)}
await ev(`location.hash="#/piece/${PIECE}/play";1`);await sleep(9000);
for(let k=0;k<rounds+3;k++){await tap("next page",{at:[720,640]},0)}
for(let k=0;k<rounds;k++){await tap("page back",{at:[80,640]},0)}
const bar=async()=>{if(!(await find({name:"Check"}))){adb("shell","input swipe 600 960 600 960 80");await sleep(1200)}};
for(let k=0;k<rounds;k++){await bar();await tap("Play to Check",{name:"Check"},0);await sleep(1500);await tap("Check to Play",{name:"Play"},0);await sleep(1500);await bar();await tap("Play to Edit",{name:"Edit"},0);await sleep(2500);await tap("Edit to Play",{name:"Play"},0);await sleep(1500)}
const med=l=>{const s=l.filter(v=>v!=null).sort((a,b)=>a-b);return s[Math.floor(s.length/2)]};
console.log("ms from the lift to the first changed frame painted: median (worst) | of that Android's tap wait | tries | address changed | pressed look seen");
for(const [n,l] of Object.entries(all))console.log(n.padEnd(18),med(l.map(x=>x.lift)),`(${Math.max(...l.map(x=>x.lift??0))})`,"|",med(l.map(x=>x.tapwait)),"|",l.length,"|",l.filter(x=>x.hash).length,"|",l.filter(x=>x.pressed).length);
process.exit(0);
