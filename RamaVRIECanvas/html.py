"""Embedded rich-workspace HTML template and asset linker."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

# ======================================================================================================
# Front-end (HTML/CSS/JS). Placeholders: __LIBS__ (script tags) and __CSS_LINKS__ (stylesheets).
# ======================================================================================================
LIBS = {
    "marked": ("https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js", "marked.min.js"),
    "purify": ("https://cdn.jsdelivr.net/npm/dompurify@3.1.6/dist/purify.min.js", "purify.min.js"),
    "hljs": ("https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js", "highlight.min.js"),
    "chart": ("https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js", "chart.umd.min.js"),
    "mermaid": ("https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js", "mermaid.min.js"),
    "katex": ("https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js", "katex.min.js"),
}
CSS_LIBS = {"katex": ("https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css", "katex.min.css")}

TEMPLATE = r"""<!doctype html>
<html data-theme="light"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
__CSS_LINKS__
<style>
:root{--bg:#fff;--fg:#1c1c21;--muted:#6a6a75;--card:#f6f6f9;--border:#e0e0e7;--accent:#4c6ef5;--code:#f4f4f8;--ok:#12b886;--warn:#f59f00;--bad:#fa5252;
  --hk:#d6336c;--hs:#2b8a3e;--hn:#e8590c;--ht:#5f3dc4;--hv:#1971c2;color-scheme:light}
[data-theme=dark]{--bg:#141417;--fg:#ececf2;--muted:#9a9aa7;--card:#1d1d22;--border:#33333b;--accent:#8097ff;--code:#1a1a1f;
  --hk:#ff8fab;--hs:#8ce99a;--hn:#ffa94d;--ht:#b197fc;--hv:#74c0fc;color-scheme:dark}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.65 -apple-system,"Segoe UI",system-ui,sans-serif;-webkit-print-color-adjust:exact}
#chat{max-width:880px;margin:0 auto;padding:28px 22px 120px}
.msg{margin:0 0 26px}
.msg.user{display:flex;justify-content:flex-end}
.msg.user .content{background:var(--accent);color:#fff;padding:9px 16px;border-radius:20px;max-width:78%;white-space:pre-wrap;word-break:break-word}
.msg.system{text-align:center;color:var(--muted);font-size:13px;margin:14px 0}.msg.system .content{display:inline-block;text-align:left}
.atts{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:6px}.atts img{max-height:120px;max-width:200px;border-radius:12px;display:block}
.achip{background:rgba(255,255,255,.2);border-radius:999px;padding:2px 10px;font-size:12px}
.content>.blk:first-child>:first-child{margin-top:0}.content>.blk:last-child>:last-child{margin-bottom:0}
h1,h2,h3,h4{line-height:1.25;margin:1.5em 0 .5em;letter-spacing:-.01em}h1{font-size:1.7em}h2{font-size:1.4em}h3{font-size:1.15em}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
p{margin:.7em 0}hr{border:0;border-top:1px solid var(--border);margin:1.6em 0}
ul,ol{padding-left:1.4em}li{margin:.25em 0}li input{margin-right:.5em}
img{max-width:100%;border-radius:10px}.blk img{cursor:zoom-in}
code,kbd{font:13px ui-monospace,"SF Mono",Menlo,Consolas,monospace}
:not(pre)>code{background:var(--code);padding:.15em .45em;border-radius:7px;border:1px solid var(--border)}
kbd{background:var(--card);border:1px solid var(--border);border-bottom-width:2px;border-radius:7px;padding:.1em .5em}
mark{background:rgba(250,204,21,.35);color:inherit;padding:0 .2em;border-radius:4px}
blockquote{margin:1em 0;padding:.1em 1em;border-left:3px solid var(--border);color:var(--muted)}
.callout{border:1px solid var(--border);border-left:4px solid var(--c,var(--accent));border-radius:14px;background:var(--card);padding:.7em 1em;color:var(--fg)}
.callout .ct{font-weight:650;font-size:.82em;letter-spacing:.05em;text-transform:uppercase;color:var(--c,var(--accent));margin-bottom:.2em}
.k-note{--c:#4c6ef5}.k-tip{--c:#12b886}.k-important{--c:#7950f2}.k-warning{--c:#f59f00}.k-danger{--c:#fa5252}
.math-block{overflow-x:auto;margin:1em 0;text-align:center}
.hljs-keyword,.hljs-selector-tag,.hljs-literal,.hljs-built_in{color:var(--hk)}
.hljs-string,.hljs-attr,.hljs-template-variable,.hljs-regexp{color:var(--hs)}
.hljs-number,.hljs-symbol,.hljs-bullet{color:var(--hn)}
.hljs-comment,.hljs-quote,.hljs-meta,.hljs-doctag{color:var(--muted);font-style:italic}
.hljs-title,.hljs-section,.hljs-title.function_,.hljs-title.class_{color:var(--ht)}
.hljs-type,.hljs-variable,.hljs-name,.hljs-tag,.hljs-params{color:var(--hv)}
.hljs-addition{color:var(--ok)}.hljs-deletion{color:var(--bad)}
/* artifact card */
.art{margin:1.1em 0;border:1px solid var(--border);border-radius:18px;background:var(--card);overflow:visible;position:relative}
.art>header{display:flex;align-items:center;gap:10px;padding:8px 10px 8px 16px;border-bottom:1px solid var(--border)}
.art .kind{font-size:11px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--accent)}
.art .title{color:var(--muted);font-size:13px;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.art .actions{display:flex;gap:6px;position:relative}
.art .body{padding:14px 16px;border-radius:0 0 18px 18px;overflow:auto;position:relative}
.btn{font:600 12px inherit;font-family:inherit;color:var(--muted);background:transparent;border:1px solid var(--border);border-radius:999px;padding:4px 12px;cursor:pointer}
.btn:hover{color:var(--fg);background:var(--bg)}.btn.on{color:var(--accent);border-color:var(--accent)}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent)}.btn:disabled{opacity:.55;cursor:default}
.menu{position:absolute;right:0;top:32px;z-index:20;min-width:170px;background:var(--bg);border:1px solid var(--border);border-radius:14px;padding:6px;box-shadow:0 12px 32px rgba(0,0,0,.25)}
.menu button{display:block;width:100%;text-align:left;background:none;border:0;color:var(--fg);font:13px inherit;font-family:inherit;padding:7px 10px;border-radius:9px;cursor:pointer}
.menu button:hover{background:var(--card)}
.art pre{margin:0;padding:0;background:transparent;overflow:auto}.art pre code.hljs{background:transparent;padding:0}
.art pre.wrap code{white-space:pre-wrap;word-break:break-word}
.body.collapsed{max-height:340px;overflow:hidden}.body.collapsed::after{content:"";position:absolute;left:0;right:0;bottom:0;height:60px;background:linear-gradient(transparent,var(--card));pointer-events:none}
pre.pending{margin:1.1em 0;padding:14px 16px;border:1px dashed var(--border);border-radius:18px;background:var(--card);overflow:auto;color:var(--muted);white-space:pre-wrap}
.chartwrap{position:relative;height:340px}.loading{color:var(--muted)}.err{color:var(--bad);white-space:pre-wrap;margin:0}
.body svg{max-width:100%;height:auto;display:block;margin:0 auto}
.tablewrap{overflow:auto;max-height:440px}.art table{border-collapse:collapse;width:100%;font-size:14px}
.art th,.art td{padding:8px 12px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap}
.art th.num,.art td.num{text-align:right}
.art th{position:sticky;top:0;background:var(--card);cursor:pointer;user-select:none;font-weight:650}
.art th.asc::after{content:" \25B2";font-size:9px;color:var(--accent)}.art th.desc::after{content:" \25BC";font-size:9px;color:var(--accent)}
.art tbody tr:hover{background:rgba(127,127,160,.08)}
.filter{font:13px inherit;font-family:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:4px 12px;width:150px;outline:0}
.filter:focus{border-color:var(--accent)}
iframe.widget{width:100%;border:0;display:block;min-height:60px;background:transparent}
/* new blocks */
.form{display:grid;gap:12px}.frow{display:grid;gap:4px;font-size:13px}.frow.check{display:flex;align-items:center;gap:8px}
.flabel{font-weight:600;color:var(--muted)}.frow.check .flabel{order:2;color:var(--fg)}
.frow input:not([type=checkbox]):not([type=range]),.frow select,.frow textarea{font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:7px 10px;outline:0}
.frow input:focus,.frow select:focus,.frow textarea:focus{border-color:var(--accent)}.fout{color:var(--muted);font-size:12px}
.form .btn.primary{justify-self:start;padding:7px 18px;font-size:13px}
.choices{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:2px}.btn.chip{font-size:13px;padding:7px 14px;color:var(--fg)}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.metric{background:var(--bg);border:1px solid var(--border);border-radius:14px;padding:12px 14px}
.ml{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}.mv{font-size:26px;font-weight:700;line-height:1.2}.mv small{font-size:13px;color:var(--muted);margin-left:4px}
.md{font-size:13px;font-weight:600}.md.pos{color:var(--ok)}.md.neg{color:var(--bad)}
.steps{list-style:none;padding:0;margin:0}.steps li{display:flex;gap:12px;margin:0;padding:6px 0}
.sdot{width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:12px;border:2px solid var(--border);color:var(--muted);flex:none}
.s-done .sdot{background:var(--ok);border-color:var(--ok);color:#fff}.s-error .sdot{background:var(--bad);border-color:var(--bad);color:#fff}
.s-active .sdot{border-color:var(--accent);color:var(--accent);animation:pulse 1.2s ease-in-out infinite}
@keyframes pulse{50%{box-shadow:0 0 0 5px rgba(76,110,245,.2)}}
.sdet{color:var(--muted);font-size:13px}.bar{height:10px;border-radius:999px;background:var(--bg);border:1px solid var(--border);overflow:hidden}
.bar>i{display:block;height:100%;background:var(--accent);border-radius:999px}.barlbl{display:flex;justify-content:space-between;font-size:13px;margin:8px 0 4px}
.tabbar{display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap}.static>.blk>:first-child{margin-top:0}
.thinking{margin:1em 0;padding:8px 14px;border:1px dashed var(--border);border-radius:14px;background:transparent;color:var(--muted);font-size:14px}
.thinking summary{cursor:pointer;font-weight:600}
.jt{font:13px ui-monospace,Menlo,Consolas,monospace;line-height:1.55}.jt details>*:not(summary){margin-left:18px}.jt summary{cursor:pointer}
.jk{color:var(--hv)}.jm{color:var(--muted)}.jv-s{color:var(--hs)}.jv-n{color:var(--hn)}.jv-b{color:var(--hk)}
pre.diff{font:13px ui-monospace,Menlo,Consolas,monospace}.dl{display:block;padding:0 8px;white-space:pre}
.dl.a{background:rgba(18,184,134,.15);color:var(--ok)}.dl.d{background:rgba(250,82,82,.15);color:var(--bad)}.dl.h{color:var(--accent)}.dl.m{color:var(--muted)}
pre.term{font:13px/1.45 ui-monospace,Menlo,Consolas,monospace;background:#0d0d10;color:#d4d4d8;padding:12px 14px;border-radius:12px;max-height:420px;overflow:auto;white-space:pre-wrap;word-break:break-word}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px}.gallery figure{margin:0}
.gallery img{width:100%;height:150px;object-fit:cover;cursor:zoom-in}.gallery figcaption{font-size:12px;color:var(--muted);margin-top:4px}
.filecard{display:flex;align-items:center;gap:12px}.fico{font-size:26px}.fname{font-weight:600}.fsize{color:var(--muted);font-size:12px}
.overlay{position:fixed;inset:0;z-index:100;background:rgba(0,0,0,.55);display:grid;place-items:center;padding:3vh 3vw}
.obox{background:var(--bg);border:1px solid var(--border);border-radius:20px;width:min(1200px,100%);max-height:94vh;overflow:auto;padding:12px}
.ohead{display:flex;justify-content:space-between;align-items:center;margin:0 4px 6px;color:var(--muted);font-size:13px}
.overlay .art{margin:0}.overlay .chartwrap{height:72vh}.overlay .tablewrap{max-height:none}.overlay iframe.widget{min-height:70vh}
.overlay pre.term{max-height:none}.overlay .body.collapsed{max-height:none}.overlay .body.collapsed::after{display:none}
.overlay img.big{max-width:100%;max-height:78vh;display:block;margin:0 auto}
.streaming .content>.blk.txt:last-child>:last-child::after{content:"";display:inline-block;width:.5em;height:1.05em;margin-left:3px;vertical-align:-.15em;background:var(--accent);border-radius:3px;animation:blink 1s steps(2) infinite}
@keyframes blink{50%{opacity:0}}
.mactions{display:flex;gap:6px;margin-top:10px;opacity:0;transition:opacity .2s}.msg:hover .mactions{opacity:1}
#jump{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:50;box-shadow:0 6px 20px rgba(0,0,0,.25);background:var(--bg)}
@media print{.mactions,.actions,#jump,.filter{display:none!important}.art{break-inside:avoid}.body.collapsed{max-height:none}.body.collapsed::after{display:none}}

/* v2: virtualisation, fade-in, table skeleton */
.msg{content-visibility:auto;contain-intrinsic-size:auto 420px}
.msg.user,.msg.system,.msg.streaming,.msg:has(.menu),.msg:has(.overlay),.msg:has(iframe.widget){content-visibility:visible}
.msg.unmounted .mactions{opacity:.35}
.blk.fresh{animation:vfade .28s ease-out both}
@keyframes vfade{from{opacity:.25}to{opacity:1}}
.tskel{margin:1.1em 0;border:1px solid var(--border);border-radius:14px;padding:12px 14px;display:grid;gap:11px;background:var(--card)}
.tsr{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:14px}
.tsr i{display:block;height:12px;border-radius:6px;background:linear-gradient(90deg,var(--border),var(--bg),var(--border));background-size:200% 100%;animation:shim 1.3s linear infinite}
.tsr:first-child i{height:14px;opacity:.9}
@keyframes shim{to{background-position:-200% 0}}
code.mathpending{opacity:.65}
@media (prefers-reduced-motion:reduce){.blk.fresh{animation:none}.tsr i{animation:none}}
@media print{.msg{content-visibility:visible!important}}
</style>
__LIBS__
</head><body><div id="chat"></div><button id="jump" class="btn" hidden>&#8595; Latest</button>
<script>
"use strict";
if(typeof marked==="undefined"||typeof DOMPurify==="undefined"){
  document.body.innerHTML='<pre style="padding:20px;color:#fa5252;white-space:pre-wrap">marked / DOMPurify failed to load (offline?). Put marked.min.js and purify.min.js in assets_dir.</pre>';
  throw new Error("core libs missing");
}
/* ================= helpers ================= */
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const hash=s=>{let h=5381;for(let i=0;i<s.length;i++)h=((h<<5)+h+s.charCodeAt(i))|0;return (h>>>0).toString(36)};
const cssVar=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const el=(t,c,h)=>{const e=document.createElement(t);if(c)e.className=c;if(h!=null)e.innerHTML=h;return e};
const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
function saveBlob(b,name){const a=document.createElement("a");a.href=URL.createObjectURL(b);a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)}
const saveText=(t,n,m="text/plain")=>saveBlob(new Blob([t],{type:m+";charset=utf-8"}),n);
function flash(btn,msg,cls){if(!btn)return;const o=btn.textContent;btn.textContent=msg;if(cls)btn.classList.add(cls);setTimeout(()=>{btn.textContent=o;if(cls)btn.classList.remove(cls)},1200)}
async function copyText(t,btn){try{await navigator.clipboard.writeText(t)}catch(e){const ta=el("textarea");ta.value=t;document.body.appendChild(ta);ta.select();document.execCommand("copy");ta.remove()}flash(btn,"Copied","on")}
const csvCell=v=>{v=String(v??"");return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
const toCSV=(head,rows)=>[head,...rows].map(r=>r.map(csvCell).join(",")).join("\n");
function parseCSV(s){const rows=[];let r=[],f="",q=false;for(let i=0;i<s.length;i++){const c=s[i];
  if(q){if(c==='"'){if(s[i+1]==='"'){f+='"';i++}else q=false}else f+=c}
  else if(c==='"')q=true;else if(c===","){r.push(f);f=""}else if(c==="\n"){r.push(f);rows.push(r);r=[];f=""}else if(c!=="\r")f+=c}
  if(f!==""||r.length){r.push(f);rows.push(r)}return rows}
const isNum=v=>v!==""&&!isNaN(parseFloat(String(v).replace(/[,%$\s]/g,"")));
const toNum=v=>parseFloat(String(v).replace(/[,%$\s]/g,""));
const EXT={python:"py",py:"py",javascript:"js",js:"js",typescript:"ts",ts:"ts",json:"json",html:"html",css:"css",bash:"sh",sh:"sh",shell:"sh",zsh:"sh",sql:"sql",yaml:"yml",yml:"yml",rust:"rs",go:"go",java:"java",c:"c",cpp:"cpp",csharp:"cs",markdown:"md",md:"md",powershell:"ps1"};
const RUNNABLE=new Set(["bash","sh","shell","zsh","python","py","powershell"]);
const PALETTE=["#4c6ef5","#12b886","#f59f00","#e64980","#7950f2","#15aabf","#fa5252","#82c91e"];
const SAFE_IMG=/^(https:\/\/|data:image\/(png|jpe?g|gif|webp|svg\+xml)[;,]|blob:)/i;
let THEME_MODE="auto",EFF="light",SPEED="smooth",mid=0,wid=0,sid=0;
function parseInfo(info){info=(info||"").trim();const m=/^(\S*)\s*([\s\S]*)$/.exec(info);const rest=m[2]||"";
  const t=/title=(?:"([^"]*)"|'([^']*)'|(\S+))/.exec(rest);return {lang:(m[1]||"").toLowerCase(),title:t?(t[1]??t[2]??t[3]):"",rest}}
const nearBottom=(px=90)=>innerHeight+scrollY>=document.documentElement.scrollHeight-px;
/* scroll controller: "follow" = pinned to the newest content. Scrolling up releases it; reaching the bottom (or Latest) re-engages it. */
const SC={follow:true,prog:false,y:0,raf:0};
function hardBottom(){SC.prog=true;scrollTo(0,document.documentElement.scrollHeight);requestAnimationFrame(()=>{SC.prog=false;SC.y=scrollY})}
function pin(){if(SC.raf)return;SC.raf=requestAnimationFrame(()=>{SC.raf=0;if(SC.follow)hardBottom()})}
const toBottom=()=>{SC.follow=true;hardBottom()};

/* ================= Python bridge ================= */
let BR=null;const OUT=[],PEND=new Map();let cid=0;
const HAS_PY=()=>!!(window.qt&&window.qt.webChannelTransport);
function toPy(o){const s=JSON.stringify(o);if(BR)BR.post(s);else OUT.push(s)}
const emitPy=(name,data)=>toPy({type:"event",name,data});
function callPy(name,args,origin="page"){return new Promise((res,rej)=>{if(!HAS_PY())return rej(new Error("no Python bridge"));const id=++cid;PEND.set(id,{res,rej});toPy({type:"call",id,name,args,origin})})}
if(HAS_PY()&&window.QWebChannel)new QWebChannel(qt.webChannelTransport,ch=>{BR=ch.objects.bridge;OUT.splice(0).forEach(s=>BR.post(s));toPy({type:"ready"})});

/* ================= lazy libraries + worker ================= */
const LIBCFG=__LIBCFG__;
const LIBNEED={chart:["chart"],mermaid:["mermaid"],math:["katex"],latex:["katex"],tex:["katex"]};
const libReady=n=>!!(LIBCFG[n]&&window[LIBCFG[n].global]);
const libP={};
const idle=(fn,t=300)=>window.requestIdleCallback?requestIdleCallback(fn,{timeout:t}):setTimeout(fn,16);
async function libSource(n,kind){const c=LIBCFG[n];
  if(c&&(kind==="css"?(c.css&&c.css.local):c.local)&&HAS_PY()){try{return await callPy("__lib",{name:n,kind:kind||"js"})}catch(e){}}
  return null}
function injectStyle(text){const s=document.createElement("style");s.textContent=text;document.head.append(s)}
function linkStyle(url){return new Promise(res=>{const l=document.createElement("link");l.rel="stylesheet";l.href=url;l.onload=l.onerror=()=>res();document.head.append(l)})}
function scriptTag(url){return new Promise((res,rej)=>{const s=document.createElement("script");s.src=url;s.onload=()=>res();s.onerror=()=>rej(new Error("failed to load "+url));document.head.append(s)})}
function loadLib(n){
  const c=LIBCFG[n];if(!c)return Promise.reject(new Error("unknown library "+n));
  if(libReady(n))return Promise.resolve();
  if(libP[n])return libP[n];
  return libP[n]=(async()=>{
    const cssP=c.css?(async()=>{const t=await libSource(n,"css");if(t!=null)injectStyle(t);else await linkStyle(c.css.url)})():null;
    const src=await libSource(n);
    if(src!=null){const s=document.createElement("script");s.textContent=src;document.head.append(s)}else await scriptTag(c.url);
    if(cssP)await cssP;
    if(!libReady(n))throw new Error(n+" did not initialise");
    configureLibs();if(n==="katex")upgradeMath();
  })().catch(e=>{delete libP[n];throw e});
}
const loadLibs=a=>Promise.all(a.map(loadLib));
function configureLibs(){
  if(window.mermaid)mermaid.initialize({startOnLoad:false,theme:EFF==="dark"?"dark":"default",securityLevel:"strict",flowchart:{htmlLabels:false}});
  if(window.Chart){Chart.defaults.color=cssVar("--muted");Chart.defaults.borderColor=cssVar("--border");Chart.defaults.font.family=getComputedStyle(document.body).fontFamily}
}
/* heavy, DOM-free work (highlight.js, big CSV parses) runs in one Web Worker; every job has a main-thread idle fallback */
const WK={p:null,pend:new Map(),n:0,dead:false};
const WORKER_BODY=`onmessage=e=>{const m=e.data;try{
 if(m.t==="hl"){if(!__H)throw new Error("highlight.js unavailable");let v=null;if(m.lang&&__H.getLanguage(m.lang))v=__H.highlight(m.code,{language:m.lang,ignoreIllegals:true}).value;postMessage({id:m.id,ok:true,v})}
 else if(m.t==="csv"){postMessage({id:m.id,ok:true,v:parseCSV(m.text)})}
 else throw new Error("unknown job "+m.t)
}catch(err){postMessage({id:m.id,ok:false,v:String(err&&err.message||err)})}}`;
function workerBoot(){
  if(WK.p)return WK.p;
  return WK.p=(async()=>{
    if(typeof Worker==="undefined")throw new Error("no Worker");
    const src=await libSource("hljs");
    const head=src!=null?src+"\n;":"try{importScripts("+JSON.stringify(LIBCFG.hljs.url)+")}catch(e){}\n";
    const body=head+"const __H=typeof hljs!==\"undefined\"?hljs:null;\n"+parseCSV.toString()+"\n"+WORKER_BODY;
    const w=new Worker(URL.createObjectURL(new Blob([body],{type:"text/javascript"})));
    w.onmessage=e=>{const m=e.data,p=WK.pend.get(m.id);if(!p)return;WK.pend.delete(m.id);m.ok?p.res(m.v):p.rej(new Error(m.v))};
    w.onerror=()=>{WK.dead=true;WK.pend.forEach(p=>p.rej(new Error("worker failed")));WK.pend.clear()};
    return w})().catch(e=>{WK.dead=true;throw e});
}
function workerCall(t,payload){
  if(WK.dead)return Promise.reject(new Error("worker unavailable"));
  return workerBoot().then(w=>new Promise((res,rej)=>{const id=++WK.n;WK.pend.set(id,{res,rej});w.postMessage(Object.assign({t,id},payload))}));
}
/* syntax highlighting: paint instantly (cache / highlighted prefix + plain suffix), then upgrade from the worker */
const HLC=new Map(),HLP={},HLI={};
const hlKey=(l,c)=>l+"\0"+c.length+":"+hash(c);
function hlStore(l,c,html){const k=hlKey(l,c);if(HLC.size>300)HLC.delete(HLC.keys().next().value);HLC.set(k,html);HLP[l]={code:c,html}}
function hlInitial(lang,code){
  if(!lang)return esc(code);
  const k=hlKey(lang,code);if(HLC.has(k))return HLC.get(k);
  const p=HLP[lang];if(p&&p.code.length&&code.startsWith(p.code))return p.html+esc(code.slice(p.code.length));
  return esc(code);
}
function hlMain(lang,code){return loadLib("hljs").then(()=>new Promise(r=>idle(()=>{try{r(hljs.getLanguage(lang)?hljs.highlight(code,{language:lang,ignoreIllegals:true}).value:null)}catch(e){r(null)}},600)))}
function hlRequest(lang,code){return workerCall("hl",{lang,code}).catch(()=>hlMain(lang,code))}
function hlApply(c,lang,code,html){const h=html==null?esc(code):html;hlStore(lang,code,h);if(c.isConnected)c.innerHTML=h}
function hlSchedule(c,lang,code,live){
  if(!lang||HLC.has(hlKey(lang,code)))return;
  if(!live){hlRequest(lang,code).then(h=>hlApply(c,lang,code,h)).catch(()=>{});return}
  const s=HLI[lang]||(HLI[lang]={busy:false,next:null});s.next={c,code};          /* live tails: coalesce to the newest text */
  const pump=()=>{if(s.busy||!s.next)return;const {c,code}=s.next;s.next=null;s.busy=true;
    hlRequest(lang,code).then(h=>hlApply(c,lang,code,h)).catch(()=>{}).finally(()=>{s.busy=false;pump()})};
  pump();
}
/* placeholders for artifacts whose library (or parse job) is still loading */
function lazyBuild(need,lang,code,p,opts){
  const {fig,body}=makeArt(lang==="mermaid"?"Diagram":lang==="chart"?"Chart":"Math","",[]);body.append(el("div","loading","Loading\u2026"));
  loadLibs(need).then(()=>{const real=build(lang,code,p,opts);if(fig.isConnected)fig.replaceWith(real);else dispose(real)})
    .catch(e=>{body.innerHTML="";body.append(el("pre","err",esc(e.message||e)))});
  return fig;
}
const CSV_BIG=40000,CSVC=new Map();
function asyncCsv(code,p,opts){
  const {fig,body}=makeArt("CSV","",[]);body.append(el("div","loading","Parsing\u2026"));
  const key=hash(code)+":"+code.length;
  const job=CSVC.has(key)?Promise.resolve(CSVC.get(key)):workerCall("csv",{text:code.trim()})
    .catch(()=>new Promise(r=>idle(()=>r(parseCSV(code.trim())),600)))
    .then(rows=>{if(CSVC.size>8)CSVC.delete(CSVC.keys().next().value);CSVC.set(key,rows);return rows});
  job.then(rows=>{if(!rows.length)throw new Error("empty");const real=tableFrom(rows[0],rows.slice(1));
    if(!opts.big)addExpand(real,()=>build("csv",code,p,{big:true}),p.title||"csv");
    if(fig.isConnected)fig.replaceWith(real);else dispose(real)})
    .catch(e=>{body.innerHTML="";body.append(el("pre","err",esc(e.message||e)))});
  return fig;
}

/* ================= theme ================= */
const mq=matchMedia("(prefers-color-scheme: dark)");
const THEME_VARS=["--bg","--fg","--muted","--card","--border","--accent","--ok","--bad"];
const themeVars=()=>Object.fromEntries(THEME_VARS.map(v=>[v,cssVar(v)]));
function applyTheme(mode){
  THEME_MODE=mode;const eff=mode==="auto"?(mq.matches?"dark":"light"):mode;const changed=eff!==EFF;EFF=eff;
  document.documentElement.dataset.theme=eff;
  configureLibs();
  $$("iframe.widget").forEach(f=>f.contentWindow&&f.contentWindow.postMessage({t:"theme",mode:eff,vars:themeVars()},"*"));
  if(changed)messages.forEach(m=>m.rerender());
  emitPy("theme",{mode:eff});
}
mq.addEventListener("change",()=>THEME_MODE==="auto"&&applyTheme("auto"));

/* ================= overlay + disposal ================= */
function dispose(n){if(!n)return;if(n._dispose)n._dispose();if(n.querySelectorAll)$$(".art",n).forEach(a=>a._dispose&&a._dispose())}
function closeOverlay(){const o=$(".overlay");if(o){dispose(o);o.remove()}}
function openOverlay(make,title){closeOverlay();
  const ov=el("div","overlay"),box=el("div","obox"),hd=el("div","ohead",`<span>${esc(title||"")}</span>`),x=el("button","btn","Close \u2715");x.type="button";x.onclick=closeOverlay;hd.append(x);
  box.append(hd,make());ov.append(box);ov.onclick=e=>{if(e.target===ov)closeOverlay()};document.body.append(ov)}
addEventListener("keydown",e=>{if(e.key==="Escape")closeOverlay()});
function addExpand(fig,make,title){const b=el("button","btn","\u2922");b.type="button";b.title="Expand";b.onclick=()=>openOverlay(make,title);const a=$(".actions",fig);a&&a.prepend(b)}

/* ================= artifact card ================= */
function makeArt(kind,title,actions,extra){
  const f=el("figure","art"),h=el("header"),body=el("div","body"),titleEl=el("span","title",esc(title||""));
  h.append(el("span","kind",esc(kind)),titleEl);
  if(extra)h.insertBefore(extra,h.lastChild);
  const box=el("div","actions");
  for(const a of actions){
    const b=el("button","btn",esc(a.label));b.type="button";
    if(a.menu){
      b.onclick=e=>{e.stopPropagation();const open=$(".menu",box);$$(".menu").forEach(m=>m.remove());if(open)return;
        const m=el("div","menu");for(const it of a.menu){const mb=el("button",null,esc(it.label));mb.onclick=ev=>{ev.stopPropagation();m.remove();it.fn()};m.append(mb)}box.append(m)};
    }else b.onclick=()=>a.fn(b);
    box.append(b);
  }
  h.append(box);f.append(h,body);return {fig:f,body,titleEl};
}
document.addEventListener("click",()=>$$(".menu").forEach(m=>m.remove()));
function errArt(kind,msg,src){const {fig,body}=makeArt(kind+" error","",[{label:"Copy source",fn:b=>copyText(src,b)}]);body.append(el("pre","err",esc(msg)));return fig}

/* ================= math ================= */
function tex(s,display){
  if(window.katex){try{return katex.renderToString(s,{displayMode:display,throwOnError:false})}catch(e){return `<code>${esc(s)}</code>`}}
  loadLib("katex").catch(()=>{});            /* KaTeX is loaded on first use; placeholders are upgraded in place */
  return `<code class="mathpending" data-d="${display?1:0}" data-t="${esc(s)}">${esc(s)}</code>`;
}
function upgradeMath(){$$(".mathpending").forEach(n=>{const h=tex(n.dataset.t,n.dataset.d==="1");if(window.katex){const tp=document.createElement("template");tp.innerHTML=DOMPurify.sanitize(h);n.replaceWith(tp.content)}})}
function buildMath(code){const {fig,body}=makeArt("Math","",[{label:"Copy TeX",fn:b=>copyText(code,b)}]);body.innerHTML=tex(code,true);return fig}

/* ================= ANSI ================= */
const ANSI16=["#000","#cd3131","#0dbc79","#e5e510","#2472c8","#bc3fbc","#11a8cd","#e5e5e5","#666","#f14c4c","#23d18b","#f5f543","#3b8eea","#d670d6","#29b8db","#fff"];
function c256(n){if(n<16)return ANSI16[n];if(n>=232){const v=8+(n-232)*10;return `rgb(${v},${v},${v})`}n-=16;const r=Math.floor(n/36),g=Math.floor(n/6)%6,b=n%6,f=x=>x?55+x*40:0;return `rgb(${f(r)},${f(g)},${f(b)})`}
const stripAnsi=s=>s.replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g,"").replace(/\x1b\[[0-9;?]*[A-Za-z]/g,"");
function ansiToHtml(src){
  const text=src.replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)/g,"").split("\n").map(l=>{const p=l.split("\r").filter(x=>x!=="");return p.length?p[p.length-1]:""}).join("\n");
  let st={},out="",last=0,m;const re=/\x1b\[([0-9;?]*)([A-Za-z])/g;
  const emit=t=>{if(!t)return;const css=[];if(st.fg)css.push("color:"+st.fg);if(st.bg)css.push("background:"+st.bg);if(st.b)css.push("font-weight:700");if(st.d)css.push("opacity:.65");if(st.i)css.push("font-style:italic");if(st.u)css.push("text-decoration:underline");
    out+=css.length?`<span style="${css.join(";")}">${esc(t)}</span>`:esc(t)};
  while((m=re.exec(text))){emit(text.slice(last,m.index));last=re.lastIndex;if(m[2]!=="m")continue;
    const c=m[1]===""?[0]:m[1].split(";").map(Number);
    for(let i=0;i<c.length;i++){const n=c[i];
      if(n===0)st={};else if(n===1)st.b=1;else if(n===2)st.d=1;else if(n===3)st.i=1;else if(n===4)st.u=1;else if(n===22){st.b=0;st.d=0}else if(n===23)st.i=0;else if(n===24)st.u=0;
      else if(n>=30&&n<=37)st.fg=ANSI16[n-30];else if(n>=90&&n<=97)st.fg=ANSI16[n-90+8];else if(n===39)st.fg=null;
      else if(n>=40&&n<=47)st.bg=ANSI16[n-40];else if(n>=100&&n<=107)st.bg=ANSI16[n-100+8];else if(n===49)st.bg=null;
      else if(n===38||n===48){const k=n===38?"fg":"bg";if(c[i+1]===5){st[k]=c256(c[i+2]|0);i+=2}else if(c[i+1]===2){st[k]=`rgb(${c[i+2]|0},${c[i+3]|0},${c[i+4]|0})`;i+=4}}}}
  emit(text.slice(last));return out;
}
function buildTerminal(code,p,opts){
  const lang=p.lang||"terminal";
  const {fig,body}=makeArt(lang,p.title||"",[{label:"Copy",fn:b=>copyText(stripAnsi(code),b)},{label:"Save",fn:()=>saveText(stripAnsi(code),"output.txt")}]);
  const pre=el("pre","term");pre.innerHTML=ansiToHtml(code);body.append(pre);return fig;
}

/* ================= code / diff / json ================= */
function jsonTree(v,key,depth=0){
  const label=key!==undefined?`<span class="jk">${esc(key)}</span>: `:"";
  if(v&&typeof v==="object"){
    const arr=Array.isArray(v),ks=Object.keys(v),d=el("details");d.open=depth<2;
    d.append(el("summary",null,`${label}<span class="jm">${arr?"[":"{"}${ks.length}${arr?"]":"}"}</span>`));
    ks.forEach(k=>d.append(jsonTree(v[k],k,depth+1)));return d;
  }
  const cls=typeof v==="string"?"jv-s":typeof v==="number"?"jv-n":"jv-b";
  return el("div",null,`${label}<span class="${cls}">${esc(typeof v==="string"?JSON.stringify(v):String(v))}</span>`);
}
function buildJsonView(code){
  let v;try{v=JSON.parse(code)}catch(e){return errArt("JSON",e.message,code)}
  const {fig,body}=makeArt("JSON","",[{label:"Toggle all",fn:()=>{const ds=$$("details",body),open=ds.some(d=>!d.open);ds.forEach(d=>d.open=open)}},{label:"Copy",fn:b=>copyText(JSON.stringify(v,null,2),b)}]);
  const t=el("div","jt");t.append(jsonTree(v));body.append(t);return fig;
}
function buildDiff(code,p){
  const {fig,body}=makeArt("diff",p.title||"",[{label:"Copy",fn:b=>copyText(code,b)},{label:"Save",fn:()=>saveText(code,"changes.diff")}]);
  const pre=el("pre","diff");
  pre.innerHTML=code.split("\n").map(l=>{const c=l.startsWith("@@")?"h":/^(\+\+\+|---|diff |index )/.test(l)?"m":l[0]==="+"?"a":l[0]==="-"?"d":"";return `<span class="dl ${c}">${esc(l)||" "}</span>`}).join("");
  body.append(pre);return fig;
}
function buildCode(code,p,opts={}){
  const lang=p.lang,lines=code.split("\n").length,acts=[];let pre,tree=null,obj;
  if(lang==="json"&&!opts.live){try{obj=JSON.parse(code)}catch(e){}
    if(obj&&typeof obj==="object")acts.push({label:"Tree",fn:b=>{if(!tree){tree=el("div","jt");tree.append(jsonTree(obj));body.append(tree)}const on=b.classList.toggle("on");tree.hidden=!on;pre.hidden=on}})}
  acts.push({label:"Wrap",fn:b=>{pre.classList.toggle("wrap");b.classList.toggle("on")}});
  if(HAS_PY()&&RUNNABLE.has(lang)&&!opts.live)acts.push({label:"\u25B6 Run",fn:()=>emitPy("code_run",{lang,code})});
  acts.push({label:"Copy",fn:b=>copyText(code,b)});
  acts.push({label:"Save",fn:()=>saveText(code,p.title&&/\.\w+$/.test(p.title)?p.title:"snippet."+(EXT[lang]||"txt"))});
  const long=lines>40&&!opts.live&&!opts.big;
  if(long)acts.unshift({label:"Expand",fn:b=>{const c=body.classList.toggle("collapsed");b.textContent=c?"Expand":"Collapse"}});
  const {fig,body}=makeArt(lang||"code",p.title||`${lines} line${lines===1?"":"s"}`,acts);
  pre=el("pre");const c=el("code","hljs");c.innerHTML=hlInitial(lang,code);
  pre.append(c);body.append(pre);if(long)body.classList.add("collapsed");hlSchedule(c,lang,code,!!opts.live);return fig;
}

/* ================= chart ================= */
function buildChart(src){
  if(!window.Chart)return errArt("Chart","Chart.js is not loaded",src);
  let spec;try{spec=JSON.parse(src)}catch(e){return errArt("Chart",e.message,src)}
  const cfg=spec.data?spec:{type:spec.type||"line",data:{labels:spec.labels,datasets:spec.datasets||[]},options:spec.options||{}};
  cfg.options=cfg.options||{};cfg.options.responsive=true;cfg.options.maintainAspectRatio=false;
  if(spec.stacked)cfg.options.scales=Object.assign({x:{stacked:true},y:{stacked:true}},cfg.options.scales||{});
  const circ=["pie","doughnut","polarArea"].includes(cfg.type);
  (cfg.data.datasets||[]).forEach((d,i)=>{const c=PALETTE[i%PALETTE.length];d.data??=d.values;d._u=d.backgroundColor!==undefined;
    if(circ){d.backgroundColor??=(cfg.data.labels||[]).map((_,j)=>PALETTE[j%PALETTE.length]);d.borderWidth??=0}
    else{d.borderColor??=c;d.backgroundColor??=c+(cfg.type==="line"?"33":"cc");if(cfg.type==="line"){d.tension??=.35;d.fill??=false}}});
  cfg.plugins=[{id:"bg",beforeDraw(ch){const x=ch.ctx;x.save();x.globalCompositeOperation="destination-over";x.fillStyle=cssVar("--card");x.fillRect(0,0,ch.width,ch.height);x.restore()}}];
  const title=spec.title||cfg.options.plugins?.title?.text||cfg.type+" chart";
  const wrap=el("div","chartwrap"),cv=el("canvas");wrap.append(cv);let chart;
  const ds=()=>cfg.data.datasets||[];
  const rows=()=>(cfg.data.labels||[]).map((l,i)=>[l,...ds().map(d=>Array.isArray(d.data)?(typeof d.data[i]==="object"?JSON.stringify(d.data[i]):d.data[i]):"")]);
  const actions=[],SW={line:"bar",bar:"line",pie:"doughnut",doughnut:"pie"};
  if(SW[cfg.type])actions.push({label:cap(SW[cfg.type]),fn:b=>{const nt=SW[chart.config.type];chart.config.type=nt;
    if(nt==="line"||nt==="bar")chart.data.datasets.forEach((d,i)=>{if(!d._u)d.backgroundColor=PALETTE[i%PALETTE.length]+(nt==="line"?"33":"cc")});
    chart.update();b.textContent=cap(SW[nt])}});
  actions.push({label:"Export",menu:[
    {label:"PNG image",fn:()=>cv.toBlob(b=>saveBlob(b,"chart.png"))},
    {label:"CSV data",fn:()=>saveText(toCSV(["label",...ds().map((d,i)=>d.label||"series"+(i+1))],rows()),"chart.csv","text/csv")},
    {label:"Chart.js JSON",fn:()=>saveText(JSON.stringify(spec,null,2),"chart.json","application/json")}]});
  const {fig,body}=makeArt("Chart",title,actions);fig.dataset.ts="1";body.append(wrap);chart=new Chart(cv,cfg);fig._dispose=()=>chart.destroy();return fig;
}

/* ================= table ================= */
function tableData(t){const hd=[...(t.tHead?.rows[0]?.cells||[])].map(c=>c.textContent.trim());
  const rows=[...(t.tBodies[0]?.rows||[])].map(r=>[...r.cells].map(c=>c.textContent.trim()));return {hd,rows}}
function enhanceTable(t){
  if(!t.tBodies.length)t.append(el("tbody"));
  const f=el("input","filter");f.placeholder="Filter\u2026";
  const total=()=>t.tBodies[0].rows.length;
  const act=[{label:"Chart",fn:b=>{
      if(fig._chart){dispose(fig._chart);fig._chart.remove();fig._chart=null;b.classList.remove("on");return}
      const d=tableData(t),cols=d.hd.map((h,i)=>({h,i})).filter(x=>x.i>0&&d.rows.length&&d.rows.every(r=>r[x.i]===""||isNum(r[x.i])));
      if(!cols.length){flash(b,"No numeric columns");return}
      loadLib("chart").then(()=>{const c=buildChart(JSON.stringify({type:"bar",title:"Chart of table",data:{labels:d.rows.map(r=>r[0]),datasets:cols.map(x=>({label:x.h,data:d.rows.map(r=>toNum(r[x.i])||0)}))}}));
      fig.after(c);fig._chart=c;b.classList.add("on")}).catch(()=>flash(b,"Chart unavailable"))}},
    {label:"Copy",fn:b=>{const d=tableData(t);copyText([d.hd,...d.rows].map(r=>r.join("\t")).join("\n"),b)}},
    {label:"Export",menu:[
      {label:"CSV",fn:()=>{const d=tableData(t);saveText(toCSV(d.hd,d.rows),"table.csv","text/csv")}},
      {label:"JSON",fn:()=>{const d=tableData(t);saveText(JSON.stringify(d.rows.map(r=>Object.fromEntries(d.hd.map((h,i)=>[h,r[i]]))),null,2),"table.json","application/json")}},
      {label:"Markdown",fn:()=>{const d=tableData(t);saveText(["| "+d.hd.join(" | ")+" |","|"+d.hd.map(()=>"---").join("|")+"|",...d.rows.map(r=>"| "+r.join(" | ")+" |")].join("\n"),"table.md","text/markdown")}}]}];
  const {fig,body,titleEl}=makeArt("Table",`${total()} rows`,act,f);
  const wrap=el("div","tablewrap");wrap.append(t);body.append(wrap);
  const d0=tableData(t);d0.hd.forEach((_,i)=>{if(d0.rows.length&&d0.rows.every(r=>r[i]===""||isNum(r[i])))[...t.rows].forEach(r=>r.cells[i]&&r.cells[i].classList.add("num"))});
  [...t.tHead.rows[0].cells].forEach((th,i)=>th.onclick=()=>{
    const dir=th.classList.contains("asc")?"desc":"asc";t.querySelectorAll("th").forEach(x=>x.classList.remove("asc","desc"));th.classList.add(dir);
    const rs=[...t.tBodies[0].rows];rs.sort((a,b)=>{const x=a.cells[i].textContent.trim(),y=b.cells[i].textContent.trim();
      const c=isNum(x)&&isNum(y)?toNum(x)-toNum(y):x.localeCompare(y,undefined,{numeric:true});return dir==="asc"?c:-c});rs.forEach(r=>t.tBodies[0].append(r))});
  f.oninput=()=>{const q=f.value.toLowerCase();let n=0;[...t.tBodies[0].rows].forEach(r=>{const ok=r.textContent.toLowerCase().includes(q);r.style.display=ok?"":"none";if(ok)n++});titleEl.textContent=q?`${n} / ${total()} rows`:`${total()} rows`};
  return fig;
}
function tableFrom(cols,rows){
  const t=el("table"),th=el("thead"),tr=el("tr");cols.forEach(c=>{const h=el("th");h.textContent=c;tr.append(h)});th.append(tr);t.append(th);
  const tb=el("tbody");rows.forEach(r=>{const x=el("tr");cols.forEach((_,i)=>{const d=el("td");d.textContent=r[i]??"";x.append(d)});tb.append(x)});t.append(tb);return enhanceTable(t);
}
function buildTable(src){
  let spec;try{spec=JSON.parse(src)}catch(e){return errArt("Table",e.message,src)}
  let cols,rows;if(Array.isArray(spec)){cols=[...new Set(spec.flatMap(o=>Object.keys(o)))];rows=spec.map(o=>cols.map(c=>o[c]??""))}else{cols=spec.columns;rows=spec.rows}
  return tableFrom(cols,rows);
}
function buildCsv(src){const r=parseCSV(src.trim());if(!r.length)return errArt("CSV","empty",src);return tableFrom(r[0],r.slice(1))}

/* ================= mermaid / svg ================= */
function svgToPng(svg,scale=2){return new Promise((res,rej)=>{const s=new XMLSerializer().serializeToString(svg),vb=svg.viewBox&&svg.viewBox.baseVal;
  const r=svg.getBoundingClientRect(),w=(vb&&vb.width)||r.width,h=(vb&&vb.height)||r.height,img=new Image();
  img.onload=()=>{const c=el("canvas");c.width=w*scale;c.height=h*scale;const x=c.getContext("2d");x.fillStyle=cssVar("--card");x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0,c.width,c.height);c.toBlob(res)};
  img.onerror=rej;img.src="data:image/svg+xml;charset=utf-8,"+encodeURIComponent(s)})}
const svgActions=(body,src,name)=>[{label:"Copy",fn:b=>copyText(src,b)},{label:"Export",menu:[
  {label:"SVG",fn:()=>{const s=$("svg",body);s&&saveText(new XMLSerializer().serializeToString(s),name+".svg","image/svg+xml")}},
  {label:"PNG image",fn:async()=>{const s=$("svg",body);if(s)saveBlob(await svgToPng(s),name+".png")}}]}];
let mmQueue=Promise.resolve();
function buildMermaid(src){
  if(!window.mermaid)return errArt("Diagram","mermaid is not loaded",src);
  const acts=[];const {fig,body}=makeArt("Diagram","",acts);fig.dataset.ts="1";
  acts.push(...svgActions(body,src,"diagram"));acts[1].menu.push({label:"Mermaid source",fn:()=>saveText(src,"diagram.mmd")});
  // actions are read when the card is built, so rebuild the action box with the final list
  const box=$(".actions",fig);box.innerHTML="";acts.forEach(a=>{const b=el("button","btn",esc(a.label));b.type="button";
    if(a.menu)b.onclick=e=>{e.stopPropagation();const open=$(".menu",box);$$(".menu").forEach(m=>m.remove());if(open)return;const m=el("div","menu");a.menu.forEach(it=>{const mb=el("button",null,esc(it.label));mb.onclick=ev=>{ev.stopPropagation();m.remove();it.fn()};m.append(mb)});box.append(m)};
    else b.onclick=()=>a.fn(b);box.append(b)});
  body.append(el("div","loading","Rendering diagram\u2026"));const id="mm"+(++mid);
  mmQueue=mmQueue.then(()=>new Promise(r=>idle(r,500))).then(()=>mermaid.render(id,src)).then(r=>{body.innerHTML=r.svg}).catch(e=>{body.innerHTML="";body.append(el("pre","err",esc(e.message||e)));document.getElementById("d"+id)?.remove()});
  return fig;
}
function buildSvg(src){
  const clean=DOMPurify.sanitize(src,{USE_PROFILES:{svg:true,svgFilters:true}});
  const acts=[];const {fig,body}=makeArt("SVG","",acts);body.innerHTML=clean;acts.push(...svgActions(body,src,"graphic"));
  const box=$(".actions",fig);acts.forEach(a=>{const b=el("button","btn",esc(a.label));b.type="button";
    if(a.menu)b.onclick=e=>{e.stopPropagation();const open=$(".menu",box);$$(".menu").forEach(m=>m.remove());if(open)return;const m=el("div","menu");a.menu.forEach(it=>{const mb=el("button",null,esc(it.label));mb.onclick=ev=>{ev.stopPropagation();m.remove();it.fn()};m.append(mb)});box.append(m)};
    else b.onclick=()=>a.fn(b);box.append(b)});
  return fig;
}

/* ================= widget (sandboxed html/js with a Python-aware SDK) ================= */
function widgetDoc(src,id){
  const vars=THEME_VARS.map(v=>`${v}:${cssVar(v)}`).join(";");
  const sdk=`<script>(()=>{const P=window.parent,id=${JSON.stringify(id)},pend={},L={};let n=0;
const rich=window.rich={emit:(name,data)=>P.postMessage({wid:id,t:"emit",name,data},"*"),
 call:(name,args)=>new Promise((res,rej)=>{const c=++n;pend[c]={res,rej};P.postMessage({wid:id,t:"call",c,name,args},"*")}),
 prompt:text=>P.postMessage({wid:id,t:"prompt",text},"*"),on:(name,fn)=>{(L[name]=L[name]||[]).push(fn)},theme:{},onTheme:null};
addEventListener("message",e=>{const d=e.data||{};
 if(d.t==="result"&&pend[d.c]){d.ok?pend[d.c].res(d.value):pend[d.c].rej(new Error(d.value));delete pend[d.c]}
 else if(d.t==="event"){(L[d.name]||[]).forEach(f=>f(d.data))}
 else if(d.t==="theme"){document.documentElement.dataset.theme=d.mode;for(const k in d.vars)document.documentElement.style.setProperty(k,d.vars[k]);rich.theme=d;rich.onTheme&&rich.onTheme(d)}});
new ResizeObserver(()=>P.postMessage({wid:id,t:"h",h:Math.ceil(document.documentElement.getBoundingClientRect().height)},"*")).observe(document.documentElement)})()<\/script>`;
  return `<!doctype html><html data-theme="${EFF}"><head><meta charset="utf-8"><style>:root{${vars};color-scheme:${EFF}}body{margin:0;padding:2px;background:transparent;color:var(--fg);font:14px/1.5 system-ui,sans-serif}
button,input,select,textarea{font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:6px 12px}button{cursor:pointer}button:hover{border-color:var(--accent)}</style></head><body>${src}${sdk}</body></html>`;
}
function buildWidget(src,p){
  const id="w"+(++wid),fr=el("iframe","widget");fr.setAttribute("sandbox","allow-scripts");fr._id=id;fr.srcdoc=widgetDoc(src,id);
  const {fig,body}=makeArt("Widget",p.title||"interactive",[{label:"Reload",fn:()=>{fr.srcdoc=widgetDoc(src,id)}},{label:"Copy",fn:b=>copyText(src,b)},{label:"Save HTML",fn:()=>saveText(widgetDoc(src,id),"widget.html","text/html")}]);
  body.style.padding="8px";body.append(fr);return fig;
}
addEventListener("message",e=>{const d=e.data;if(!d||!d.wid)return;
  const f=$$("iframe.widget").find(x=>x._id===d.wid&&x.contentWindow===e.source);if(!f)return;
  if(d.t==="h")f.style.height=Math.min(900,d.h+4)+"px";
  else if(d.t==="emit")emitPy("widget_event",{name:d.name,data:d.data});
  else if(d.t==="prompt")emitPy("prompt",{text:String(d.text)});
  else if(d.t==="call"){const reply=(ok,value)=>f.contentWindow&&f.contentWindow.postMessage({t:"result",c:d.c,ok,value},"*");
    callPy(d.name,d.args,"widget").then(v=>reply(true,v),err=>reply(false,err.message))}
});

/* ================= images / media / files ================= */
function normImages(src){let v;try{v=JSON.parse(src)}catch(e){v=src.split("\n").map(s=>s.trim()).filter(Boolean)}
  if(v&&!Array.isArray(v))v=v.images||[v];return v.map(x=>typeof x==="string"?{src:x}:x).filter(x=>x&&SAFE_IMG.test(x.src||""))}
function bigImage(x){
  const acts=[];if(/^data:/i.test(x.src))acts.push({label:"Save",fn:()=>{const a=el("a");a.href=x.src;a.download=x.name||"image";document.body.append(a);a.click();a.remove()}});
  else acts.push({label:"Open",fn:()=>emitPy("open_url",{url:x.src})});
  const {fig,body}=makeArt("Image",x.alt||x.caption||"",acts);const i=el("img","big");i.src=x.src;i.alt=x.alt||"";body.append(i);return fig;
}
function buildImages(src){
  const imgs=normImages(src);if(!imgs.length)return errArt("Image","No valid image sources (https:, data:image/ or blob: only)",src);
  const {fig,body}=makeArt(imgs.length>1?"Gallery":"Image",imgs.length>1?imgs.length+" images":(imgs[0].alt||""),[]);
  const g=el("div",imgs.length>1?"gallery":"");
  imgs.forEach(x=>{const fg=el("figure");fg.style.margin="0";const i=el("img");i.src=x.src;i.alt=x.alt||"";i.loading="lazy";i.onclick=()=>openOverlay(()=>bigImage(x),x.alt||"");fg.append(i);
    if(x.caption)fg.append(el("figcaption",null,esc(x.caption)));g.append(fg)});
  body.append(g);return fig;
}
function buildMedia(src){
  let v;try{v=JSON.parse(src)}catch(e){v={src:src.trim()}}
  const url=v.src||"";if(!/^(https:|data:(audio|video)\/|blob:)/i.test(url))return errArt("Media","Blocked or missing source",src);
  const type=v.type||(/^data:video|\.(mp4|webm|mov)(\?|$)/i.test(url)?"video":"audio");
  const {fig,body}=makeArt(type,v.title||"",[]);const m=el(type);m.controls=true;m.src=url;m.style.width="100%";body.append(m);
  fig._dispose=()=>{try{m.pause();m.removeAttribute("src");m.load()}catch(e){}};return fig;
}
function buildFile(src){
  let v;try{v=JSON.parse(src)}catch(e){return errArt("File",e.message,src)}
  const name=v.name||"file",bytes=()=>{if(v.base64){const b=atob(v.base64),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u}return new TextEncoder().encode(v.text||"")};
  const size=v.base64?Math.floor(v.base64.length*3/4):new TextEncoder().encode(v.text||"").length;
  const kb=size>1048576?(size/1048576).toFixed(1)+" MB":size>1024?(size/1024).toFixed(1)+" KB":size+" B";
  const {fig,body}=makeArt("File","",[]);const row=el("div","filecard",`<span class="fico">\uD83D\uDCC4</span><div><div class="fname">${esc(name)}</div><div class="fsize">${esc(v.mime||"")} \u00B7 ${kb}</div></div>`);
  const b=el("button","btn primary","Save");b.type="button";b.style.marginLeft="auto";
  b.onclick=()=>v.href?emitPy("open_url",{url:v.href}):saveBlob(new Blob([bytes()],{type:v.mime||"application/octet-stream"}),name);
  row.append(b);body.append(row);return fig;
}

/* ================= interactive: form / choices ================= */
function buildForm(src){
  let spec;try{spec=JSON.parse(src)}catch(e){return errArt("Form",e.message,src)}
  const {fig,body}=makeArt("Form",spec.title||"",[]);const form=el("form","form"),inputs=[];
  (spec.fields||[]).forEach((fd,i)=>{
    const name=fd.name||("f"+i),type=fd.type||"text",row=el("label","frow");row.append(el("span","flabel",esc(fd.label||name)));let inp;
    if(type==="textarea"){inp=el("textarea");inp.rows=fd.rows||3}
    else if(type==="select"){inp=el("select");(fd.options||[]).forEach(o=>{const op=el("option");op.value=typeof o==="object"?o.value:o;op.textContent=typeof o==="object"?(o.label??o.value):o;inp.append(op)})}
    else{inp=el("input");inp.type=type}
    if(type==="range"||type==="number")["min","max","step"].forEach(k=>{if(fd[k]!=null)inp[k]=fd[k]});
    if(fd.placeholder)inp.placeholder=fd.placeholder;if(fd.required)inp.required=true;
    if(fd.default!=null){if(type==="checkbox")inp.checked=!!fd.default;else inp.value=fd.default}
    inp.name=name;
    if(type==="range"){const out=el("output","fout",esc(inp.value));inp.oninput=()=>{out.textContent=inp.value};row.append(inp,out)}else row.append(inp);
    if(type==="checkbox")row.classList.add("check");
    form.append(row);inputs.push({name,type,inp});
  });
  const sb=el("button","btn primary",esc(spec.submit||"Submit"));sb.type="submit";form.append(sb);
  form.onsubmit=e=>{e.preventDefault();const values={};
    inputs.forEach(({name,type,inp})=>{values[name]=type==="checkbox"?inp.checked:(type==="number"||type==="range")?Number(inp.value):inp.value});
    emitPy("form_submit",{id:spec.id||spec.title||"form",values});
    if(!spec.reusable){inputs.forEach(x=>{x.inp.disabled=true});sb.disabled=true;sb.textContent="Submitted \u2713"}};
  body.append(form);return fig;
}
function buildChoices(src){
  let spec;try{spec=JSON.parse(src)}catch(e){return errArt("Choices",e.message,src)}
  if(Array.isArray(spec))spec={options:spec};
  const opts=(spec.options||[]).map(o=>typeof o==="object"?{label:o.label??String(o.value),value:o.value??o.label}:{label:String(o),value:o});
  const {fig,body}=makeArt("Choices",spec.prompt||"",[]);const row=el("div","choices"),sel=new Set(),id=spec.id||spec.prompt||"choice";let go=null;
  const lock=()=>{$$("button",row).forEach(x=>{x.disabled=true});if(go)go.disabled=true};
  opts.forEach((o,i)=>{const b=el("button","btn chip",esc(o.label));b.type="button";
    b.onclick=()=>{if(spec.multi){if(sel.has(i))sel.delete(i);else sel.add(i);b.classList.toggle("on");go.disabled=!sel.size;return}
      b.classList.add("on");lock();emitPy("choice",{id,value:o.value,label:o.label})};row.append(b)});
  body.append(row);
  if(spec.multi){go=el("button","btn primary","Confirm");go.type="button";go.disabled=true;
    go.onclick=()=>{const ch=[...sel].map(i=>opts[i]);lock();emitPy("choice",{id,value:ch.map(c=>c.value),label:ch.map(c=>c.label).join(", ")})};body.append(go)}
  return fig;
}

/* ================= display: metrics / steps / progress / tabs / thinking ================= */
function buildMetrics(src){
  let v;try{v=JSON.parse(src)}catch(e){return errArt("Metrics",e.message,src)}
  if(!Array.isArray(v))v=v.items||[];
  const {fig,body}=makeArt("Metrics","",[]);const g=el("div","metrics");
  v.forEach(m=>{const d=String(m.delta??""),cls=/^\s*[-\u2212]/.test(d)?"neg":d?"pos":"";
    g.append(el("div","metric",`<div class="ml">${esc(m.label)}</div><div class="mv">${esc(m.value)}${m.unit?`<small>${esc(m.unit)}</small>`:""}</div>${d?`<div class="md ${cls}">${esc(d)}</div>`:""}`))});
  body.append(g);return fig;
}
const SICON={done:"\u2713",active:"\u25CF",pending:"",error:"\u2715"};
function buildSteps(src){
  let v;try{v=JSON.parse(src)}catch(e){return errArt("Steps",e.message,src)}
  const arr=Array.isArray(v)?v:(v.steps?v.steps:[v]);
  const {fig,body}=makeArt(arr.some(x=>x.title!==undefined)?"Steps":"Progress",(!Array.isArray(v)&&v.title)||"",[]);
  if(arr.some(x=>x.title!==undefined)){
    const ul=el("ul","steps");arr.forEach(s=>{const st=s.status||"pending";
      ul.append(el("li","s-"+st,`<span class="sdot">${SICON[st]??""}</span><div><div>${esc(s.title)}</div>${s.detail?`<div class="sdet">${esc(s.detail)}</div>`:""}</div>`))});body.append(ul);
  }else arr.forEach(b=>{const max=b.max??100,pct=Math.max(0,Math.min(100,100*(b.value||0)/max));
    body.append(el("div",null,`<div class="barlbl"><span>${esc(b.label||"")}</span><span>${Math.round(pct)}%</span></div><div class="bar"><i style="width:${pct}%"></i></div>`))});
  return fig;
}
function buildTabs(src){
  let v;try{v=JSON.parse(src)}catch(e){return errArt("Tabs",e.message,src)}
  if(!Array.isArray(v))v=v.tabs||[];
  const {fig,body}=makeArt("Tabs","",[]);const bar=el("div","tabbar"),panes=el("div");
  v.forEach((t,i)=>{const b=el("button","btn tab"+(i?"":" on"),esc(t.title||"Tab "+(i+1)));b.type="button";const p=renderStatic(t.markdown||"");p.hidden=!!i;
    b.onclick=()=>{$$(".tab",bar).forEach(x=>x.classList.remove("on"));b.classList.add("on");[...panes.children].forEach(x=>{x.hidden=true});p.hidden=false};bar.append(b);panes.append(p)});
  body.append(bar,panes);return fig;
}
function buildThinking(code,opts){
  const d=el("details","thinking");d.open=!!opts.live;d.append(el("summary",null,opts.live?"Thinking\u2026":"Thought process"));d.append(renderStatic(code));
  const w=el("figure","art");w.style.border="0";w.style.background="transparent";w.append(d);return w;
}

/* ================= block registry ================= */
const SPECIAL=new Set(["chart","table","csv","mermaid","widget","svg","image","gallery","media","form","choices","metrics","steps","progress","tabs","thinking","file","jsonview","math","latex","tex","diff","patch","terminal","ansi","log"]);
const NOEXPAND=new Set(["form","choices","metrics","steps","progress","file","thinking","tabs"]);
const LIVE=new Set(["thinking","terminal","ansi","log","diff","patch"]);
const isLive=l=>LIVE.has(l)||!SPECIAL.has(l);
function build(lang,code,p,opts={}){
  p=p||{lang,title:"",rest:""};let fig;
  const need=LIBNEED[lang];if(need&&!need.every(libReady))return lazyBuild(need,lang,code,p,opts);
  switch(lang){
    case "chart":fig=buildChart(code);break;
    case "table":fig=buildTable(code);break;
    case "csv":fig=code.length>CSV_BIG?asyncCsv(code,p,opts):buildCsv(code);break;
    case "mermaid":fig=buildMermaid(code);break;
    case "widget":fig=buildWidget(code,p);break;
    case "svg":fig=buildSvg(code);break;
    case "image":case "gallery":fig=buildImages(code);break;
    case "media":fig=buildMedia(code);break;
    case "form":fig=buildForm(code);break;
    case "choices":fig=buildChoices(code);break;
    case "metrics":fig=buildMetrics(code);break;
    case "steps":case "progress":fig=buildSteps(code);break;
    case "tabs":fig=buildTabs(code);break;
    case "thinking":fig=buildThinking(code,opts);break;
    case "file":fig=buildFile(code);break;
    case "jsonview":fig=buildJsonView(code);break;
    case "math":case "latex":case "tex":fig=buildMath(code);break;
    case "diff":case "patch":fig=buildDiff(code,p);break;
    case "terminal":case "ansi":case "log":fig=buildTerminal(code,p,opts);break;
    default:fig=buildCode(code,p,opts);
  }
  if(!opts.big&&!opts.live&&!NOEXPAND.has(lang)&&$(".actions",fig))addExpand(fig,()=>build(lang,code,p,{big:true}),p.title||lang||"code");
  return fig;
}

/* ================= markdown pipeline ================= */
const mathInline=/^(?:\$(?!\s)((?:\\[\s\S]|[^$\n\\])+?)(?<!\s)\$(?!\d)|\\\(([\s\S]+?)\\\))/;
const mathBlock=/^(?:\$\$\n?([\s\S]+?)\n?\$\$|\\\[\n?([\s\S]+?)\n?\\\])[ \t]*(?:\n|$)/;
marked.use({gfm:true,extensions:[
  {name:"mathBlock",level:"block",start(s){const i=s.search(/\$\$|\\\[/);return i<0?undefined:i},
    tokenizer(s){const m=mathBlock.exec(s);if(m)return {type:"mathBlock",raw:m[0],text:(m[1]??m[2]).trim()}},renderer:t=>`<div class="math-block">${tex(t.text,true)}</div>`},
  {name:"mathInline",level:"inline",start(s){const i=s.search(/\$|\\\(/);return i<0?undefined:i},
    tokenizer(s){const m=mathInline.exec(s);if(m)return {type:"mathInline",raw:m[0],text:m[1]??m[2]}},renderer:t=>tex(t.text,false)},
  {name:"hl",level:"inline",start(s){const i=s.indexOf("==");return i<0?undefined:i},
    tokenizer(s){const m=/^==(?=\S)([^\n=]+?)==/.exec(s);if(m)return {type:"hl",raw:m[0],text:m[1]}},renderer:t=>`<mark>${esc(t.text)}</mark>`}
]});
function splitOpenFence(s){
  const re=/^ {0,3}(`{3,}|~{3,})([^\n]*)$/gm;let m,open=null;
  while((m=re.exec(s))){
    if(!open)open={ch:m[1][0],len:m[1].length,idx:m.index};
    else if(m[1][0]===open.ch&&m[1].length>=open.len&&!m[2].trim())open=null;
  }
  return open?{head:s.slice(0,open.idx),tail:s.slice(open.idx)}:{head:s,tail:""};
}
const CALL={note:"Note",tip:"Tip",important:"Important",warning:"Warning",danger:"Danger"};
function postProcess(w){
  $$("table",w).forEach(t=>{if(!t.closest(".art")){const ph=document.createComment("");t.replaceWith(ph);ph.replaceWith(enhanceTable(t))}});
  $$("blockquote",w).forEach(b=>{const p=b.firstElementChild,m=p&&/^\s*\[!(NOTE|TIP|IMPORTANT|WARNING|DANGER)\]/i.exec(p.textContent);
    if(m){const k=m[1].toLowerCase();b.className="callout k-"+k;p.innerHTML=p.innerHTML.replace(/\[!\w+\]\s*(<br>)?/i,"");b.prepend(el("div","ct",CALL[k]))}});
  $$("a[href]",w).forEach(a=>{if(a.href.startsWith("tfcc-chat-action:")){a.target="_self";return}a.target="_blank";a.rel="noopener"});
  $$("img",w).forEach(i=>{i.loading="lazy";i.onclick=()=>SAFE_IMG.test(i.src)&&openOverlay(()=>bigImage({src:i.src,alt:i.alt}),i.alt||"")});
}
function renderToken(t){
  const w=el("div","blk");
  if(t.type==="code"){const p=parseInfo(t.lang);w.classList.add("art-blk");w.append(build(p.lang,t.text,p));return w}
  w.classList.add("txt");const arr=[t];arr.links={};
  w.innerHTML=DOMPurify.sanitize(marked.parser(arr));postProcess(w);return w;
}
function renderStatic(md){const d=el("div","static");marked.lexer(md).filter(t=>t.type!=="space").forEach(t=>d.append(renderToken(t)));return d}
function pendingEl(lang,code){
  const lines=code.split("\n"),pre=el("pre","pending");pre.textContent=`${lang||"code"} \u00B7 streaming\u2026 (${lines.length} lines)\n`+lines.slice(-8).join("\n");return pre;
}

/*@pure-start*/
/* ---- streaming helpers: DOM-free, unit-tested in isolation ---- */
const WB_RE=/[\s\u2E80-\u9FFF\uAC00-\uD7AF\uFF00-\uFFEF]/;
function paraStart(s){let m,last=0;const re=/\n[ \t]*\n/g;while((m=re.exec(s)))last=m.index+m[0].length;return last}
function lastBreak(p){for(let i=p.length-1;i>=0;i--)if(WB_RE.test(p[i]))return i+1;return 0}
/* how many chars of `p` (pending text) to reveal, given a time-based budget `n`; snaps to word ends */
function snapWord(p,n,final,stalled){
  const len=p.length;
  if(n>=len)return (final||stalled)?len:lastBreak(p);
  let i=n;const lim=Math.min(len,n+24);
  while(i<lim&&!WB_RE.test(p[i]))i++;
  if(i<lim)i++;                                         /* stopped on a break char: include it */
  else if(i>=len)return (final||stalled)?len:lastBreak(p); /* ran off the end of pending mid-word */
  if(i<len){const c=p.charCodeAt(i-1);if(c>=0xD800&&c<=0xDBFF)i++}  /* never split a surrogate pair */
  return Math.min(i,len);
}
/* close dangling display math ($$ / \[) so a half-streamed block renders as math, not raw TeX */
function healBlockMath(s){
  const t=s.replace(/(^|\n) {0,3}(`{3,}|~{3,})[^\n]*\n[\s\S]*?\n {0,3}\2[`~]*[ \t]*(?=\n|$)/g,"$1");
  const d=t.match(/\$\$/g);if(d&&d.length%2)return s+"\n$$";
  const o=(t.match(/\\\[/g)||[]).length,c=(t.match(/\\\]/g)||[]).length;
  return o>c?s+"\n\\]":s;
}
/* auto-close unterminated inline markdown in one paragraph: `code`, **bold**, *em*, ~~del~~, ==hl==, $math$, [link](url */
function healSeg(seg){
  let m;
  if((m=/(!?)\[([^\[\]\n]*)\]\(([^()\s]*)$/.exec(seg)))seg=m[1]?seg.slice(0,m.index):seg+")";
  else if((m=/!\[[^\[\]\n]*(?:\](?:\()?)?$/.exec(seg)))seg=seg.slice(0,m.index);   /* half-typed image: never fetch a partial URL */
  const n=seg.length,stack=[];let i=0,cut=-1,codeClose="",mathClose="";
  const ws=c=>c===undefined||/\s/.test(c),al=c=>c!==undefined&&/[0-9A-Za-z]/.test(c);
  scan:while(i<n){
    const c=seg[i];
    if(c==="\\"){i+=2;continue}
    if(c==="`"){
      let j=i;while(seg[j]==="`")j++;
      const L=j-i;let k=j,found=-1;
      while(k<n){if(seg[k]==="`"){let q=k;while(seg[q]==="`")q++;if(q-k===L){found=k;break}k=q}else k++}
      if(found<0){if(j>=n)cut=i;else codeClose="`".repeat(L);break scan}
      i=found+L;continue;
    }
    if(c==="$"){
      if(seg[i+1]==="$"){i+=2;continue}
      let k=i+1,found=-1;
      while(k<n){const d=seg[k];if(d==="\n")break;if(d==="\\"){k+=2;continue}
        if(d==="$"&&!ws(seg[k-1])&&!/\d/.test(seg[k+1]||"")){found=k;break}k++}
      if(found>=0){i=found+1;continue}
      if(/[A-Za-z\\{(]/.test(seg[i+1]||"")&&!al(seg[i-1])){mathClose="$";break scan}
      i++;continue;
    }
    if(c==="*"||c==="_"||c==="~"||c==="="){
      let j=i;while(seg[j]===c)j++;
      const L=j-i,prev=seg[i-1],next=seg[j],atEnd=j>=n;let closed=false;const sizes=[];
      if(c==="~"||c==="="){if(L>=2)sizes.push(2)}else{let l=L;while(l>0){const w=l>=2?2:1;sizes.push(w);l-=w}}
      for(const w of sizes){
        const mk=c.repeat(w);
        const canOpen=!ws(next)&&(c==="~"||c==="="||!al(prev));
        const canClose=!ws(prev)&&(c!=="_"||!al(next));
        if(canClose&&stack.includes(mk)){while(stack.pop()!==mk);closed=true}
        else if(canOpen)stack.push(mk);
      }
      if(atEnd&&!closed){
        const top=stack[stack.length-1];
        const partial=top&&top[0]===c&&L<top.length;                         /* lone '*' typed after '**x' */
        const stray=ws(prev)&&((c==="*"||c==="_")?L>=1:L>=2);                 /* opener typed, nothing after it yet */
        if(partial||stray)cut=i;
      }
      i=j;continue;
    }
    i++;
  }
  const out=cut>=0?seg.slice(0,cut):seg,close=codeClose+mathClose+stack.reverse().join("");
  if(!close)return out;
  const tw=/\s*$/.exec(out)[0];return out.slice(0,out.length-tw.length)+close+tw;
}
function healInline(s){
  const ps=paraStart(s),seg=s.slice(ps);
  if(!seg||/(^|\n) {0,3}(`{3,}|~{3,})/.test(seg)||seg.includes("$$")||/\\[\[\(\]\)]/.test(seg))return s;
  return s.slice(0,ps)+healSeg(seg);
}
/* a table is held back as a skeleton until header + separator are complete; a trailing half-typed row is held back too */
function tableGuard(s){
  const ps=paraStart(s),seg=s.slice(ps);
  if(!seg.trim())return {text:s};
  const complete=seg.endsWith("\n"),all=seg.split("\n"),L=complete?all.slice(0,-1):all;
  if(!L.length||!L.every(l=>/^\s*\|/.test(l)))return {text:s};
  const isSep=l=>/^\s*\|\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(l);
  const cols=Math.max(1,L[0].trim().replace(/^\||\|$/g,"").split("|").length);
  const l1done=L.length>2||(L.length===2&&complete);
  if(L.length<2||!l1done)return {text:s.slice(0,ps),skel:cols};
  if(!isSep(L[1]))return {text:s};
  if(!complete&&L.length>=3)return {text:s.slice(0,s.length-all[all.length-1].length),skel:0};
  return {text:s,skel:0};
}
/* lex only the unstable tail: tokens before the last two blocks are frozen in `st` and never re-lexed */
function lexIncr(st,head,lexFn,guardFn){
  let base=st.raw;
  if(!base||!head.startsWith(base)){base="";st.raw="";st.toks=[]}
  const rest=head.slice(base.length),g=guardFn?guardFn(rest):null;
  const all=lexFn(g?g.text:rest),ns=all.filter(t=>t.type!=="space"),toks=st.toks.concat(ns);
  if(ns.length>2){
    let seen=0,cut=all.length;
    for(let i=all.length-1;i>=0;i--)if(all[i].type!=="space"&&++seen===2){cut=i;break}
    let raw="",cnt=0,safeRaw="",safeCnt=0,odd=0,br=0;
    for(let i=0;i<cut;i++){
      const t=all[i];raw+=t.raw;if(t.type!=="space")cnt++;
      if(t.type!=="code"){const r=t.raw;odd^=((r.match(/\$\$/g)||[]).length&1);br+=(r.match(/\\\[/g)||[]).length-(r.match(/\\\]/g)||[]).length}
      if(!odd&&br<=0&&t.type!=="space"){safeRaw=raw;safeCnt=cnt}   /* never freeze inside an unclosed $$ / \[ block */
    }
    if(safeRaw&&rest.startsWith(safeRaw)){st.raw=base+safeRaw;st.toks=st.toks.concat(ns.slice(0,safeCnt))}
  }
  return {toks,skel:(g&&g.skel)||0};
}
/*@pure-end*/

const REV={instant:false,minCps:90,tau:140,tauDone:70,word:true,stall:140,maxWait:120,fade:true,fadeMs:260};
const REDUCED=matchMedia("(prefers-reduced-motion: reduce)");
const VIRT={on:true,io:null};
function skelNode(cols){const d=el("div","tskel");d.setAttribute("aria-hidden","true");
  for(let r=0;r<3;r++){const row=el("div","tsr");for(let c=0;c<Math.min(cols,8);c++)row.append(el("i"));d.append(row)}return d}
const lexSafe=txt=>{try{return marked.lexer(txt)}catch(e){return [{type:"paragraph",raw:txt,text:txt,tokens:[{type:"text",raw:txt,text:txt}]}]}};
const liveGuard=s=>{const g=tableGuard(s);return {text:healInline(healBlockMath(g.text)),skel:g.skel}};

class Msg{
  constructor(role,id){
    this.role=role;this.id=id||("m"+Math.random().toString(36).slice(2,9));this.raw="";this.shown="";this.pending="";this.done=false;this.fin=false;
    this.raf=0;this.last=0;this.dirty=false;this.blocks=[];this.tailEl=null;this.skelEl=null;this.skelN=0;
    this.stRaw="";this.stToks=[];this.credit=0;this.t0=0;this.pushAt=0;this.unm=false;this.cr=false;
    this.root=el("section","msg "+role);this.root.dataset.id=this.id;this.root._m=this;
    this.content=el("div","content");this.root.append(this.content);$("#chat").append(this.root);
    if(VIRT.io)VIRT.io.observe(this.root);
  }
  reset(){
    if(this.raf)cancelAnimationFrame(this.raf);this.raf=0;this.blocks.forEach(b=>dispose(b.node));this.setTail(null);this.setSkel(0);
    this.content.innerHTML="";this.content.style.minHeight="";this.root.classList.remove("unmounted");
    this.blocks=[];this.raw=this.shown=this.pending="";this.done=false;this.fin=false;this.dirty=false;
    this.stRaw="";this.stToks=[];this.credit=0;this.t0=0;this.unm=false;this.cr=false;
    const a=$(".mactions",this.root);if(a)a.remove();
  }
  push(t){
    t=String(t);
    if(this.cr&&t[0]==="\n")t=t.slice(1);               /* \r | \n split across two chunks */
    this.cr=t.endsWith("\r");t=t.replace(/\r\n?/g,"\n");
    this.raw+=t;this.pending+=t;this.pushAt=performance.now();this.kick();
  }
  end(){this.done=true;this.kick()}
  resume(){if(this.unm)this.mount();this.done=false;this.fin=false;this.credit=0;this.t0=0;this.root.classList.add("streaming");const a=$(".mactions",this.root);if(a)a.remove()}
  setAll(md,quiet){md=String(md||"").replace(/\r\n?/g,"\n");this.raw=this.shown=md;this.pending="";this.done=true;if(this.raf){cancelAnimationFrame(this.raf);this.raf=0}this.render();this.finish(quiet)}
  kick(){if(!this.raf)this.raf=requestAnimationFrame(ts=>this.tick(ts))}
  tick(ts){
    this.raf=0;
    if(this.pending){
      /* time-based reveal: exponential catch-up on the backlog (frame-rate independent) with a floor speed, snapped to word ends */
      const dt=this.t0?Math.min(120,Math.max(1,ts-this.t0)):16;this.t0=ts;
      const back=this.pending.length;let n;
      if(REV.instant)n=back;
      else{
        this.credit=Math.min(back+8,this.credit+Math.max(REV.minCps*dt/1000,back*(1-Math.exp(-dt/(this.done?REV.tauDone:REV.tau)))));
        n=Math.min(back,Math.floor(this.credit));
        if(n>=1){
          if(REV.word){
            let m=snapWord(this.pending,n,this.done,ts-this.pushAt>REV.stall);
            if(m===0&&back>REV.maxWait)m=Math.min(back,24);        /* one endless token must not freeze the view */
            this.credit=Math.max(-24,this.credit-m);n=m;
          }else{
            if(n<back){const c=this.pending.charCodeAt(n-1);if(c>=0xD800&&c<=0xDBFF)n++}
            this.credit-=n;
          }
        }else n=0;
      }
      if(n>0){this.shown+=this.pending.slice(0,n);this.pending=this.pending.slice(n);this.dirty=true}
      if(!this.pending)this.t0=0;
    }
    if(this.dirty&&(ts-this.last>45||(!this.pending&&this.done))){this.render();this.last=ts;this.dirty=false}
    if(this.pending||this.dirty)this.kick();else if(this.done&&!this.fin)this.finish();
  }
  rerender(){   // theme change: rebuild only theme-sensitive blocks (charts, diagrams) so widgets keep their state
    if(this.role==="user"||!this.shown||this.unm)return;
    this.blocks.forEach((b,i)=>{if(b.node.querySelector("[data-ts]")){const n=renderToken(b.tok);dispose(b.node);b.node.replaceWith(n);this.blocks[i]={raw:b.raw,tok:b.tok,node:n}}});
  }
  setTail(n){if(this.tailEl){dispose(this.tailEl);this.tailEl.remove()}this.tailEl=n;if(n){this.content.append(n);const t=$(".term",n);if(t)t.scrollTop=t.scrollHeight}}
  setSkel(n){
    if(!n){if(this.skelEl){this.skelEl.remove();this.skelEl=null;this.skelN=0}return}
    if(this.skelEl&&this.skelN===n)return;
    if(this.skelEl)this.skelEl.remove();
    this.skelEl=skelNode(n);this.skelN=n;this.content.insertBefore(this.skelEl,this.tailEl);
  }
  render(){
    if(this.unm)return;
    let {head,tail}=splitOpenFence(this.shown);
    if(this.done&&tail){const f=/^ {0,3}(`{3,}|~{3,})/.exec(tail)[1];head=this.shown+"\n"+f;tail=""}
    const live=!this.done&&!tail,st={raw:this.stRaw,toks:this.stToks};
    const r=lexIncr(st,head,lexSafe,live?liveGuard:null);       /* only the unstable tail is lexed; earlier blocks are frozen */
    this.stRaw=st.raw;this.stToks=st.toks;
    const toks=r.toks,next=[],now=performance.now(),fade=REV.fade&&!this.done&&!REDUCED.matches&&this.role==="assistant"&&this.shown.length<40000   /* fade is skipped on huge replies: animating re-created nodes costs more than it gives */;
    toks.forEach((t,i)=>{
      const prev=this.blocks[i];
      if(prev&&(prev.tok===t||prev.raw===t.raw)){next.push(prev);return}
      const node=renderToken(t);
      if(fade&&t.raw.length<1500){const t0=prev&&prev.node._t0;
        if(!prev||(t0&&now-t0<REV.fadeMs)){const b=t0||now;node._t0=b;node.classList.add("fresh");node.style.animationDelay=(-(now-b))+"ms"}}
      if(prev){dispose(prev.node);prev.node.replaceWith(node)}else this.content.insertBefore(node,this.skelEl||this.tailEl);
      next.push({raw:t.raw,tok:t,node});
    });
    this.blocks.slice(toks.length).forEach(b=>{dispose(b.node);b.node.remove()});this.blocks=next;
    this.setSkel(r.skel);
    if(tail){const nl=tail.indexOf("\n"),first=nl<0?tail:tail.slice(0,nl),p=parseInfo(first.replace(/^\s*[`~]+/,"")),code=nl<0?"":tail.slice(nl+1);
      const w=el("div","blk art-blk");w.append(isLive(p.lang)?build(p.lang,code,p,{live:true}):pendingEl(p.lang,code));this.setTail(w)}
    else this.setTail(null);
    this.root.classList.toggle("streaming",!this.done);
    if(SC.follow)pin();
  }
  finish(quiet){
    this.fin=true;this.root.classList.remove("streaming");
    if(this.role==="system"||$(".mactions",this.root))return;
    const a=el("div","mactions"),c=el("button","btn","Copy markdown"),s=el("button","btn","Save .md");c.type=s.type="button";
    c.onclick=()=>copyText(this.raw,c);s.onclick=()=>saveText(this.raw,"message.md","text/markdown");a.append(c,s);
    if(HAS_PY()){const r=el("button","btn","Regenerate");r.type="button";r.onclick=()=>emitPy("regenerate",{id:this.id});a.append(r)}
    this.root.append(a);if(!quiet)emitPy("message_done",{id:this.id,markdown:this.raw});
  }
  /* virtualisation: far off-screen finished messages drop their DOM (raw text is kept) and come back when scrolled near */
  sticky(){return !!this.root.querySelector("iframe.widget,form,input,textarea,select,details[open]")}
  unmount(){
    if(this.unm||!this.fin||this.raf||this.pending||this.sticky())return;
    const sel=getSelection();if(sel&&!sel.isCollapsed&&this.root.contains(sel.anchorNode))return;
    const h=this.content.offsetHeight;if(h<120)return;
    this.blocks.forEach(b=>dispose(b.node));this.setTail(null);this.setSkel(0);this.content.textContent="";this.content.style.minHeight=h+"px";
    this.blocks=[];this.stRaw="";this.stToks=[];this.unm=true;this.root.classList.add("unmounted");
  }
  mount(){if(!this.unm)return;this.unm=false;this.content.style.minHeight="";this.root.classList.remove("unmounted");this.render()}
}
function virtInit(){
  if(!("IntersectionObserver" in window))return;
  VIRT.io=new IntersectionObserver(es=>{if(!VIRT.on)return;for(const e of es){const m=e.target._m;if(!m)continue;if(e.isIntersecting)m.mount();else m.unmount()}},{rootMargin:"2600px 0px"});
}
virtInit();

/* ================= public API ================= */
const messages=[];let cur=null;
const byId=id=>messages.find(m=>m.id===id);
const jump=$("#jump");jump.onclick=()=>toBottom();
addEventListener("scroll",()=>{
  const y=scrollY;
  if(!SC.prog){if(y<SC.y-2&&!nearBottom(8))SC.follow=false;else if(nearBottom(40))SC.follow=true}
  SC.y=y;jump.hidden=nearBottom(240);
},{passive:true});
addEventListener("wheel",e=>{if(e.deltaY<0)SC.follow=false},{passive:true});
addEventListener("touchmove",()=>{if(!nearBottom(40))SC.follow=false},{passive:true});
addEventListener("keydown",e=>{if(["PageUp","ArrowUp","Home"].includes(e.key)&&!/^(INPUT|TEXTAREA|SELECT)$/.test((e.target&&e.target.tagName)||""))SC.follow=false});
/* anything that changes the chat height (images, charts, widgets, fonts) re-pins while following, and never moves the view otherwise */
new ResizeObserver(()=>{if(SC.follow)pin();jump.hidden=nearBottom(240)}).observe($("#chat"));
function addUser(t,atts=[],id){
  const m=el("section","msg user"),c=el("div","content");id=id||("u"+Math.random().toString(36).slice(2,9));m.dataset.id=id;
  if(atts.length){const row=el("div","atts");atts.forEach(a=>{
    if(a.b64&&/^image\/(png|jpe?g|gif|webp|svg\+xml)$/.test(a.mime||"")){const i=el("img");i.src=`data:${a.mime};base64,${a.b64}`;row.append(i)}
    else row.append(el("span","achip","\uD83D\uDCCE "+esc(a.name||"file")))});c.append(row)}
  if(t){const d=el("div");d.textContent=t;c.append(d)}
  m.append(c);$("#chat").append(m);messages.push({id,role:"user",raw:t,atts,root:m,rerender(){}});toBottom();return id;
}
window.rich={
  user:addUser,
  begin(id){if(cur){cur.end();cur=null}let m=id&&byId(id);
    if(m&&m.role==="assistant")m.reset();else{m=new Msg("assistant",id);messages.push(m)}cur=m;m.render();return m.id},
  push(t){if(!cur)this.begin();cur.push(t)},
  end(){if(cur){cur.end();cur=null}},
  add(md,role,id){const m=new Msg(role==="system"?"system":"assistant",id);messages.push(m);m.setAll(md,true);if(SC.follow||nearBottom(400))toBottom()},
  replace(id,md){const m=byId(id);if(m&&m.setAll){m.reset();m.setAll(md,true)}},
  remove(id){const i=messages.findIndex(m=>m.id===id);if(i>=0){const m=messages[i];if(m.blocks)m.blocks.forEach(b=>dispose(b.node));if(VIRT.io&&m.root)VIRT.io.unobserve(m.root);m.root.remove();messages.splice(i,1)}},
  clear(){closeOverlay();messages.forEach(m=>m.blocks&&m.blocks.forEach(b=>dispose(b.node)));if(VIRT.io)VIRT.io.disconnect();$("#chat").innerHTML="";messages.length=0;cur=null;SC.follow=true},
  theme:applyTheme,speed(instant){REV.instant=!!instant;SPEED=instant?"instant":"smooth"},scrollBottom:toBottom,
  resume(id){const m=byId(id);if(!m||!m.resume)return false;if(cur&&cur!==m)cur.end();cur=m;m.resume();return true},
  reveal(c){c=c||{};if(c.minCps!=null)REV.minCps=+c.minCps;if(c.tau!=null){REV.tau=Math.max(10,+c.tau);REV.tauDone=Math.max(30,REV.tau/2)}
    if(c.word!=null)REV.word=!!c.word;if(c.fade!=null)REV.fade=!!c.fade;if(c.instant!=null)REV.instant=!!c.instant},
  virtualize(on){VIRT.on=!!on;if(!VIRT.on)messages.forEach(m=>m.mount&&m.mount());
    else if(VIRT.io)messages.forEach(m=>{if(m.root){VIRT.io.unobserve(m.root);VIRT.io.observe(m.root)}})},
  prefetch(names){(names||[]).forEach(n=>{if(n==="worker")workerBoot().catch(()=>{});else loadLib(n).catch(()=>{})})},
  state(){return messages.map(m=>({id:m.id,role:m.role,raw:m.raw,atts:m.atts||[]}))},
  load(list){this.clear();(list||[]).forEach(x=>x.role==="user"?addUser(x.raw,x.atts||[],x.id):this.add(x.raw,x.role,x.id));toBottom()},
  markdown(){return messages.map(m=>(m.role==="user"?"**You:** ":"")+m.raw).join("\n\n---\n\n")},
  resolve(id,ok,value){const p=PEND.get(id);if(!p)return;PEND.delete(id);ok?p.res(value):p.rej(new Error(value))},
  dispatch(name,data){$$("iframe.widget").forEach(f=>f.contentWindow&&f.contentWindow.postMessage({t:"event",name,data},"*"))},
  staticHtml(){
    closeOverlay();messages.forEach(m=>m.mount&&m.mount());const live=$$("canvas"),clone=document.documentElement.cloneNode(true);
    $$("canvas",clone).forEach((c,i)=>{const img=new Image();img.src=live[i].toDataURL("image/png");img.style.maxWidth="100%";c.replaceWith(img)});
    $$("script,.actions,.mactions,.filter,#jump",clone).forEach(n=>n.remove());
    return "<!doctype html>\n"+clone.outerHTML;
  }
};
applyTheme("auto");
idle(()=>workerBoot().catch(()=>{}),2000);
</script></body></html>"""


CORE_LIBS = ("marked", "purify")                      # needed immediately; everything else loads on first use
LIB_GLOBALS = {"marked": "marked", "purify": "DOMPurify", "hljs": "hljs", "chart": "Chart", "mermaid": "mermaid", "katex": "katex"}


def _lib_config(root: Optional[Path]) -> dict:
    def local(fname: str) -> bool:
        return bool(root and (root / fname).is_file())
    cfg = {}
    for name, (url, fname) in LIBS.items():
        cfg[name] = {"url": url, "local": local(fname), "global": LIB_GLOBALS[name]}
    for name, (url, fname) in CSS_LIBS.items():
        cfg[name]["css"] = {"url": url, "local": local(fname)}
    return cfg


def _build_html(assets_dir: Optional[str], *, lazy: bool = True) -> str:
    """lazy=True (default): only marked + DOMPurify are in the page; hljs/Chart/Mermaid/KaTeX load on first use
    (from assets_dir via the Python bridge, or from the CDN), so the document stays far below the 2 MB setHtml cap."""
    import json
    root = Path(assets_dir) if assets_dir else None

    def inline_or_link(table, tag_inline, tag_link, only=None):
        out = []
        for name, (url, fname) in table.items():
            if only is not None and name not in only:
                continue
            local = root / fname if root else None
            if local and local.is_file():
                data = local.read_text(encoding="utf-8", errors="replace")
                out.append(tag_inline(data.replace("</script", "<\\/script").replace("</style", "<\\/style")))
            else:
                out.append(tag_link(url))
        return "\n".join(out)

    only = CORE_LIBS if lazy else None
    libs = inline_or_link(LIBS, lambda d: f"<script>{d}</script>", lambda u: f'<script src="{u}"></script>', only)
    css = "" if lazy else inline_or_link(CSS_LIBS, lambda d: f"<style>{d}</style>", lambda u: f'<link rel="stylesheet" href="{u}">')
    cfg = json.dumps(_lib_config(root), ensure_ascii=True).replace("</", "<\\/")
    return TEMPLATE.replace("__LIBS__", libs).replace("__CSS_LINKS__", css).replace("__LIBCFG__", cfg)
