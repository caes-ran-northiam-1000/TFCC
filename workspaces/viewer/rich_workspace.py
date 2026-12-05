"""rich_workspace.py - a PySide6 toolkit for rich, multimodal, interactive pages and workspaces.

Layers (use whichever you need):

    RichPage       one web-rendered page: smooth streaming markdown + interactive "artifact" blocks,
                   two-way Python <-> page bridge (QWebChannel), sandboxed widgets that can call Python.
    ShellSession   run shell commands / code snippets with live (ANSI) output streamed into a page.
    StreamWorker   pump any (LLM) token iterator into a page from a background thread.
    RichWorkspace  a ready-made shell: tabs of pages, composer, /slash commands, !shell, attachments,
                   confirm-before-run code blocks, save/load sessions, search, zoom, exports.

Minimal use:

    app = QApplication(sys.argv)
    page = RichPage()
    page.show()
    page.begin(); page.stream("## Hi\\n"); page.end()

    @page.register("greet", widget=True)          # callable from page JS / sandboxed widgets
    def greet(args): return f"hello {args.get('name')}"

    ws = RichWorkspace(responder=lambda page, text, atts: my_llm_stream(text))   # yields str chunks
    ws.register("app.version", lambda a: "1.0", widget=True)
    ws.show()

Page API (Python):
    begin(id=None)->id  stream(chunk)  end()  stream_from(iterable_or_factory)  stop_stream()
    add_user(text, attachments=None)  add_message(md, role="assistant"|"system")  replace(id, md)  remove(id)
    clear()  set_theme("auto"|"light"|"dark")  set_stream_mode(instant: bool)  scroll_to_bottom()
    get_messages(cb)  load_messages(list)  push_to_widgets(name, data)  attach_shell(shell)
    register(name, fn, widget=False)  find(text)  export_markdown/html/pdf()
    signals: ready, event(name, payload), streaming(bool), theme_changed(str)

Fenced blocks (all become cards with Copy / Export / Expand actions where it makes sense):
    chart  table  csv  mermaid  widget  svg  image|gallery  media  math|latex  jsonview  diff
    terminal|ansi|log  form  choices  metrics  steps|progress  tabs  thinking  file  <any code lang>
    plus $inline$ / $$display$$ math, ==highlight==, GitHub callouts (> [!NOTE]), task lists, tables.

Events emitted from the page: choice, form_submit, prompt, widget_event, code_run, regenerate,
message_done, open_url.  Widgets get a tiny SDK:  rich.emit(name,data)  rich.call(name,args)->Promise
rich.prompt(text)  rich.on(name, fn)  rich.onTheme = fn.

Security model: all markdown goes through DOMPurify; widgets run in an opaque-origin sandbox
(allow-scripts only) and can only reach Python handlers registered with widget=True; code blocks never
run without a confirmation dialog; external links open in the OS browser (http/https/mailto only).

Needs: pip install PySide6 (with QtWebEngine). Libraries load from CDNs; for offline use put
marked.min.js, purify.min.js, highlight.min.js, chart.umd.min.js, mermaid.min.js, katex.min.js
(and optionally katex.min.css) in `assets_dir=` and they are inlined automatically.

----------------------------------------------------------------------------------------------------
OVERVIEW / NOTES
----------------------------------------------------------------------------------------------------
It has three layers you can use separately.

RichPage
  * Rendering: re-renders only the markdown blocks that changed while streaming, instead of rebuilding
    the whole message each frame. Also handles nested or longer fences correctly.
  * Python bridge: QWebChannel in both directions.
      - Python -> page: page.register("name", fn, widget=False).
      - Page -> Python: events such as `choice`, `form_submit`, `code_run` and `regenerate`.
      - Widgets get a small SDK: rich.call(), rich.emit(), rich.prompt() and rich.on().
        Python can push live data to them with push_to_widgets().
  * Streaming: stream_from(iterator) pumps LLM tokens in from a worker thread. stop_stream() stops it,
    and regenerate works in place.
  * State: get_messages() and load_messages() let you persist a page.
  * Block types:
      - Kept from the original: chart, table, mermaid, widget and code.
      - Added for display: csv, svg, image/gallery, media, file, $math$ / $$math$$ via KaTeX, jsonview,
        diff, ANSI terminal, metrics, steps/progress, tabs, thinking, task lists and ==highlight==.
      - Added for interaction: form and choices blocks, which send their results back to Python.
  * Card extras: an Expand overlay on every card, a Tree toggle on JSON code, and a table -> chart button.
  * Polish: a "Jump to latest" button, a built-in highlight theme with no stylesheet CDN, and print CSS.

ShellSession
  Runs commands or code snippets through QProcess and keeps ANSI color.
  page.attach_shell(shell) streams the output live into a terminal block.

RichWorkspace
  A ready-made shell around RichPage:
  * Layout: tabs that can be renamed and closed, and a composer with attachment drag-and-drop.
  * Commands: /slash commands, plus !cmd to run a shell command, extensible with @ws.command.
  * Actions: Run buttons on code blocks (with a confirm dialog before anything executes), save/load of
    sessions, find-in-page, zoom, exports and keyboard shortcuts.

To embed it, pass a responder=fn(page, text, attachments) that yields text chunks, and use
ws.register(...) to expose handlers.

Fixes relative to the original:
  * Links with target=_blank were silently dropped.
  * Several tabs would each have opened their own download dialog.
  * Widget auto-height could grow without bound.

Things to know:
  * Security: widgets run sandboxed and can only call handlers registered with widget=True. Handlers
    registered that way are effectively public to any widget the model emits, so don't expose anything
    dangerous with it.
  * Offline use: put marked.min.js, purify.min.js, highlight.min.js, chart.umd.min.js, mermaid.min.js
    and katex.min.js in `assets_dir=` and they're inlined automatically. KaTeX's fonts still come from
    the CDN unless you handle them separately.
  * Large pages: if the page exceeds about 1.8 MB (Qt's setHtml cap is 2 MB), it loads from a temp
    file instead.
"""
from __future__ import annotations

import base64
import codecs
import json
import mimetypes
import os
import random
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from PySide6.QtCore import QFile, QIODevice, QObject, QProcess, QProcessEnvironment, QThread, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QToolButton, QVBoxLayout, QWidget)

__all__ = ["RichPage", "RichWorkspace", "ShellSession", "StreamWorker"]


def _add_viewer_selection_actions(menu: QMenu, selected_text: str) -> QMenu | None:
    selected_text = selected_text.strip()
    if not selected_text:
        return None
    from components.shared.context_panel import SEARCH_URL, TRANSLATE_URL, look_up, open_url, speak
    from urllib.parse import quote

    menu.addSeparator()
    menu.addAction("Look Up", lambda: look_up(selected_text))
    menu.addAction("Read Aloud", lambda: speak(selected_text))
    services = QMenu("Services", menu)
    menu.addMenu(services)
    services.addAction(
        "Search the web",
        lambda: open_url(SEARCH_URL.format(q=quote(selected_text))),
    )
    services.addAction(
        "Translate…",
        lambda: open_url(TRANSLATE_URL.format(q=quote(selected_text))),
    )
    return services


def _add_viewer_core_actions(menu: QMenu, page: QWebEnginePage) -> None:
    menu.addAction(page.action(QWebEnginePage.WebAction.Copy))
    menu.addAction(page.action(QWebEnginePage.WebAction.SelectAll))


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
const toBottom=()=>scrollTo(0,document.documentElement.scrollHeight);

/* ================= Python bridge ================= */
let BR=null;const OUT=[],PEND=new Map();let cid=0;
const HAS_PY=()=>!!(window.qt&&window.qt.webChannelTransport);
function toPy(o){const s=JSON.stringify(o);if(BR)BR.post(s);else OUT.push(s)}
const emitPy=(name,data)=>toPy({type:"event",name,data});
function callPy(name,args,origin="page"){return new Promise((res,rej)=>{if(!HAS_PY())return rej(new Error("no Python bridge"));const id=++cid;PEND.set(id,{res,rej});toPy({type:"call",id,name,args,origin})})}
if(HAS_PY()&&window.QWebChannel)new QWebChannel(qt.webChannelTransport,ch=>{BR=ch.objects.bridge;OUT.splice(0).forEach(s=>BR.post(s));toPy({type:"ready"})});

/* ================= theme ================= */
const mq=matchMedia("(prefers-color-scheme: dark)");
const THEME_VARS=["--bg","--fg","--muted","--card","--border","--accent","--ok","--bad"];
const themeVars=()=>Object.fromEntries(THEME_VARS.map(v=>[v,cssVar(v)]));
function applyTheme(mode){
  THEME_MODE=mode;const eff=mode==="auto"?(mq.matches?"dark":"light"):mode;const changed=eff!==EFF;EFF=eff;
  document.documentElement.dataset.theme=eff;
  if(window.mermaid)mermaid.initialize({startOnLoad:false,theme:eff==="dark"?"dark":"default",securityLevel:"strict",flowchart:{htmlLabels:false}});
  if(window.Chart){Chart.defaults.color=cssVar("--muted");Chart.defaults.borderColor=cssVar("--border");Chart.defaults.font.family=getComputedStyle(document.body).fontFamily}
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
function tex(s,display){try{return window.katex?katex.renderToString(s,{displayMode:display,throwOnError:false}):`<code>${esc(s)}</code>`}catch(e){return `<code>${esc(s)}</code>`}}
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
  pre=el("pre");const c=el("code","hljs");let html;
  try{html=window.hljs&&lang&&hljs.getLanguage(lang)?hljs.highlight(code,{language:lang}).value:esc(code)}catch(e){html=esc(code)}
  c.innerHTML=html;pre.append(c);body.append(pre);if(long)body.classList.add("collapsed");return fig;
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
  const f=el("input","filter");f.placeholder="Filter\u2026";
  const total=()=>t.tBodies[0].rows.length;
  const act=[{label:"Chart",fn:b=>{
      if(fig._chart){dispose(fig._chart);fig._chart.remove();fig._chart=null;b.classList.remove("on");return}
      const d=tableData(t),cols=d.hd.map((h,i)=>({h,i})).filter(x=>x.i>0&&d.rows.length&&d.rows.every(r=>r[x.i]===""||isNum(r[x.i])));
      if(!cols.length||!window.Chart){flash(b,"No numeric columns");return}
      const c=buildChart(JSON.stringify({type:"bar",title:"Chart of table",data:{labels:d.rows.map(r=>r[0]),datasets:cols.map(x=>({label:x.h,data:d.rows.map(r=>toNum(r[x.i])||0)}))}}));
      fig.after(c);fig._chart=c;b.classList.add("on")}},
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
  mmQueue=mmQueue.then(()=>mermaid.render(id,src)).then(r=>{body.innerHTML=r.svg}).catch(e=>{body.innerHTML="";body.append(el("pre","err",esc(e.message||e)));document.getElementById("d"+id)?.remove()});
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
  switch(lang){
    case "chart":fig=buildChart(code);break;
    case "table":fig=buildTable(code);break;
    case "csv":fig=buildCsv(code);break;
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
  $$("table",w).forEach(t=>{if(!t.closest(".art"))t.replaceWith(enhanceTable(t))});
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

class Msg{
  constructor(role,id){
    this.role=role;this.id=id||("m"+Math.random().toString(36).slice(2,9));this.raw="";this.shown="";this.pending="";this.done=false;this.fin=false;
    this.raf=0;this.last=0;this.dirty=false;this.blocks=[];this.tailEl=null;
    this.root=el("section","msg "+role);this.root.dataset.id=this.id;this.content=el("div","content");this.root.append(this.content);$("#chat").append(this.root);
  }
  reset(){if(this.raf)cancelAnimationFrame(this.raf);this.raf=0;this.blocks.forEach(b=>dispose(b.node));this.setTail(null);this.content.innerHTML="";this.blocks=[];
    this.raw=this.shown=this.pending="";this.done=false;this.fin=false;this.dirty=false;const a=$(".mactions",this.root);if(a)a.remove()}
  push(t){this.raw+=t;this.pending+=t;this.kick()}
  end(){this.done=true;this.kick()}
  setAll(md,quiet){this.raw=this.shown=md;this.pending="";this.done=true;if(this.raf){cancelAnimationFrame(this.raf);this.raf=0}this.render();this.finish(quiet)}
  kick(){if(!this.raf)this.raf=requestAnimationFrame(ts=>this.tick(ts))}
  tick(ts){
    this.raf=0;
    if(this.pending){
      let n=SPEED==="instant"?this.pending.length:Math.max(2,Math.ceil(this.pending.length/10));
      if(n<this.pending.length){const c=this.pending.charCodeAt(n-1);if(c>=0xD800&&c<=0xDBFF)n++}
      this.shown+=this.pending.slice(0,n);this.pending=this.pending.slice(n);this.dirty=true;}
    if(this.dirty&&(ts-this.last>45||(!this.pending&&this.done))){this.render();this.last=ts;this.dirty=false}
    if(this.pending||this.dirty)this.kick();else if(this.done&&!this.fin)this.finish();
  }
  rerender(){   // theme change: rebuild only theme-sensitive blocks (charts, diagrams) so widgets keep their state
    if(this.role==="user"||!this.shown)return;
    this.blocks.forEach((b,i)=>{if(b.node.querySelector("[data-ts]")){const n=renderToken(b.tok);dispose(b.node);b.node.replaceWith(n);this.blocks[i]={raw:b.raw,tok:b.tok,node:n}}});
  }
  setTail(n){if(this.tailEl){dispose(this.tailEl);this.tailEl.remove()}this.tailEl=n;if(n){this.content.append(n);const t=$(".term",n);if(t)t.scrollTop=t.scrollHeight}}
  render(){
    const near=nearBottom();
    let {head,tail}=splitOpenFence(this.shown);
    if(this.done&&tail){const f=/^ {0,3}(`{3,}|~{3,})/.exec(tail)[1];head=this.shown+"\n"+f;tail=""}
    let toks;try{toks=marked.lexer(head).filter(t=>t.type!=="space")}catch(e){toks=[{type:"paragraph",raw:head,text:head,tokens:[{type:"text",raw:head,text:head}]}]}
    const next=[];
    toks.forEach((t,i)=>{
      const prev=this.blocks[i];
      if(prev&&prev.raw===t.raw){next.push(prev);return}
      const node=renderToken(t);
      if(prev){dispose(prev.node);prev.node.replaceWith(node)}else this.content.insertBefore(node,this.tailEl);
      next.push({raw:t.raw,tok:t,node});
    });
    this.blocks.slice(toks.length).forEach(b=>{dispose(b.node);b.node.remove()});this.blocks=next;
    if(tail){const nl=tail.indexOf("\n"),first=nl<0?tail:tail.slice(0,nl),p=parseInfo(first.replace(/^\s*[`~]+/,"")),code=nl<0?"":tail.slice(nl+1);
      const w=el("div","blk art-blk");w.append(isLive(p.lang)?build(p.lang,code,p,{live:true}):pendingEl(p.lang,code));this.setTail(w)}
    else this.setTail(null);
    this.root.classList.toggle("streaming",!this.done);
    if(near)toBottom();
  }
  finish(quiet){
    this.fin=true;this.root.classList.remove("streaming");
    if(this.role==="system"||$(".mactions",this.root))return;
    const a=el("div","mactions"),c=el("button","btn","Copy markdown"),s=el("button","btn","Save .md");c.type=s.type="button";
    c.onclick=()=>copyText(this.raw,c);s.onclick=()=>saveText(this.raw,"message.md","text/markdown");a.append(c,s);
    if(HAS_PY()){const r=el("button","btn","Regenerate");r.type="button";r.onclick=()=>emitPy("regenerate",{id:this.id});a.append(r)}
    this.root.append(a);if(!quiet)emitPy("message_done",{id:this.id,markdown:this.raw});
  }
}

/* ================= public API ================= */
const messages=[];let cur=null;
const byId=id=>messages.find(m=>m.id===id);
const jump=$("#jump");jump.onclick=()=>scrollTo({top:document.documentElement.scrollHeight,behavior:"smooth"});
addEventListener("scroll",()=>{jump.hidden=nearBottom(240)},{passive:true});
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
  add(md,role,id){const m=new Msg(role==="system"?"system":"assistant",id);messages.push(m);m.setAll(md,true);if(nearBottom(400))toBottom()},
  replace(id,md){const m=byId(id);if(m&&m.setAll){m.reset();m.setAll(md,true)}},
  remove(id){const i=messages.findIndex(m=>m.id===id);if(i>=0){const m=messages[i];if(m.blocks)m.blocks.forEach(b=>dispose(b.node));m.root.remove();messages.splice(i,1)}},
  clear(){closeOverlay();messages.forEach(m=>m.blocks&&m.blocks.forEach(b=>dispose(b.node)));$("#chat").innerHTML="";messages.length=0;cur=null},
  theme:applyTheme,speed(instant){SPEED=instant?"instant":"smooth"},scrollBottom:toBottom,
  state(){return messages.map(m=>({id:m.id,role:m.role,raw:m.raw,atts:m.atts||[]}))},
  load(list){this.clear();(list||[]).forEach(x=>x.role==="user"?addUser(x.raw,x.atts||[],x.id):this.add(x.raw,x.role,x.id));toBottom()},
  markdown(){return messages.map(m=>(m.role==="user"?"**You:** ":"")+m.raw).join("\n\n---\n\n")},
  resolve(id,ok,value){const p=PEND.get(id);if(!p)return;PEND.delete(id);ok?p.res(value):p.rej(new Error(value))},
  dispatch(name,data){$$("iframe.widget").forEach(f=>f.contentWindow&&f.contentWindow.postMessage({t:"event",name,data},"*"))},
  staticHtml(){
    closeOverlay();const live=$$("canvas"),clone=document.documentElement.cloneNode(true);
    $$("canvas",clone).forEach((c,i)=>{const img=new Image();img.src=live[i].toDataURL("image/png");img.style.maxWidth="100%";c.replaceWith(img)});
    $$("script,.actions,.mactions,.filter,#jump",clone).forEach(n=>n.remove());
    return "<!doctype html>\n"+clone.outerHTML;
  }
};
applyTheme("auto");
</script></body></html>"""


def _build_html(assets_dir: Optional[str]) -> str:
    root = Path(assets_dir) if assets_dir else None

    def inline_or_link(table, tag_inline, tag_link):
        out = []
        for _, (url, fname) in table.items():
            local = root / fname if root else None
            if local and local.is_file():
                data = local.read_text(encoding="utf-8", errors="replace")
                out.append(tag_inline(data.replace("</script", "<\\/script").replace("</style", "<\\/style")))
            else:
                out.append(tag_link(url))
        return "\n".join(out)

    libs = inline_or_link(LIBS, lambda d: f"<script>{d}</script>", lambda u: f'<script src="{u}"></script>')
    css = inline_or_link(CSS_LIBS, lambda d: f"<style>{d}</style>", lambda u: f'<link rel="stylesheet" href="{u}">')
    return TEMPLATE.replace("__LIBS__", libs).replace("__CSS_LINKS__", css)


# ======================================================================================================
# Python side
# ======================================================================================================
_FENCE = "`" * 10                                   # long fence so shell output can't close it
_DL_CONNECTED = False


def _dumps(o: Any) -> str:
    return json.dumps(o, default=str, ensure_ascii=False)


def _open_external(url: QUrl) -> None:
    if url.scheme() in ("http", "https", "mailto"):
        QDesktopServices.openUrl(url)


def _fence_safe(text: str) -> str:
    out, run = [], 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        out.append("`\u200b" if run >= 8 else ch)
        if run >= 8:
            run = 0
    return "".join(out)


class _Bridge(QObject):
    message = Signal(object)

    @Slot(str)
    def post(self, payload: str) -> None:
        try:
            msg = json.loads(payload)
            if isinstance(msg, dict):
                self.message.emit(msg)
        except Exception:
            pass


class _Catcher(QWebEnginePage):                       # target=_blank links land here and go to the OS browser
    def acceptNavigationRequest(self, url, nav_type, is_main):
        _open_external(url)
        return False


class _Page(QWebEnginePage):
    owner: "RichPage"

    def acceptNavigationRequest(self, url, nav_type, is_main):
        if not is_main:
            return True
        NT = QWebEnginePage.NavigationType
        if nav_type == NT.NavigationTypeLinkClicked:
            if url.scheme() == "tfcc-chat-action":
                self.owner.actionRequested.emit(
                    url.host(), url.path().lstrip("/"))
                return False
            _open_external(url)
            return False
        if nav_type in (NT.NavigationTypeFormSubmitted, NT.NavigationTypeBackForward):
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main)

    def createWindow(self, _type):
        return _Catcher(self.profile(), self)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if os.environ.get("RICH_DEBUG"):
            print(f"[js:{level.name if hasattr(level, 'name') else level}] {message} ({source}:{line})")


def _on_download(dl) -> None:                          # one profile-wide handler; routes to the originating page
    page = dl.page()
    parent = getattr(page, "owner", None)
    name = dl.downloadFileName() or "download"
    path, _ = QFileDialog.getSaveFileName(parent, "Save", os.path.join(os.path.expanduser("~"), name))
    if not path:
        dl.cancel()
        return
    dl.setDownloadDirectory(os.path.dirname(path))
    dl.setDownloadFileName(os.path.basename(path))
    dl.accept()


class StreamWorker(QThread):
    """Iterates a (blocking) source of text chunks off the GUI thread."""
    chunk = Signal(str)
    failed = Signal(str)

    def __init__(self, source, parent=None):
        super().__init__(parent)
        self._source, self._stop = source, False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        it = None
        try:
            it = self._source() if callable(self._source) else self._source
            for piece in it:
                if self._stop:
                    break
                if piece:
                    self.chunk.emit(str(piece))
        except Exception as e:                               # surfaced inside the message
            self.failed.emit(f"{type(e).__name__}: {e}")
        finally:
            close = getattr(it, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass


class ShellSession(QObject):
    """Runs one command at a time; merged stdout/stderr is streamed as text (ANSI preserved)."""
    started = Signal(str)             # label (command line)
    output = Signal(str)
    finished = Signal(int, str)       # exit code, "ok" | "crashed" | "failed" | "timeout"

    def __init__(self, cwd: Optional[str] = None, parent=None, env: Optional[dict] = None, timeout: Optional[int] = None):
        super().__init__(parent)
        self.cwd, self.env, self.timeout = cwd or os.getcwd(), env or {}, timeout
        self._proc: Optional[QProcess] = None
        self._dec = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timed_out = False
        self._tmp: Optional[str] = None

    @property
    def running(self) -> bool:
        return self._proc is not None

    def run(self, command: str) -> None:
        if os.name == "nt":
            self._start(os.environ.get("COMSPEC", "cmd.exe"), ["/d", "/s", "/c", command], command)
        else:
            self._start(os.environ.get("SHELL") or "/bin/sh", ["-c", command], command)

    def run_code(self, lang: str, code: str) -> None:
        lang = lang.lower()
        if lang in ("python", "py"):
            fd, path = tempfile.mkstemp(suffix=".py", prefix="rich_snippet_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(code)
            self._tmp = path
            self._start(sys.executable, ["-u", path], f"python snippet ({len(code.splitlines())} lines)")
        elif lang == "powershell":
            self._start("powershell", ["-NoProfile", "-Command", code], "powershell snippet")
        else:
            self.run(code)

    def run_argv(self, program: str, args: list, label: Optional[str] = None) -> None:
        self._start(program, list(args), label or " ".join([program, *args]))

    def kill(self) -> None:
        if self._proc:
            self._proc.kill()

    def _start(self, program: str, args: list, label: str) -> None:
        if self._proc:
            raise RuntimeError("a command is already running")
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.setWorkingDirectory(self.cwd)
        env = QProcessEnvironment.systemEnvironment()
        for k, v in {"FORCE_COLOR": "1", "CLICOLOR_FORCE": "1", "PYTHONUNBUFFERED": "1", "TERM": "xterm-256color", **self.env}.items():
            env.insert(k, v)
        p.setProcessEnvironment(env)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._done)
        p.errorOccurred.connect(self._error)
        self._dec = codecs.getincrementaldecoder("utf-8")("replace")
        self._proc, self._timed_out = p, False
        self.started.emit(label)
        p.start(program, args)
        if self.timeout:
            self._timer.start(self.timeout * 1000)

    def _read(self) -> None:
        if self._proc:
            text = self._dec.decode(bytes(self._proc.readAllStandardOutput()))
            if text:
                self.output.emit(text)

    def _cleanup(self) -> None:
        self._timer.stop()
        if self._proc:
            self._proc.deleteLater()
        self._proc = None
        if self._tmp:
            try:
                os.unlink(self._tmp)
            except OSError:
                pass
            self._tmp = None

    def _done(self, code: int, status) -> None:
        self._read()
        tail = self._dec.decode(b"", final=True)
        if tail:
            self.output.emit(tail)
        crashed = status == QProcess.ExitStatus.CrashExit
        state = "timeout" if self._timed_out else "crashed" if crashed else "ok"
        self._cleanup()
        self.finished.emit(code, state)

    def _error(self, err) -> None:
        if err == QProcess.ProcessError.FailedToStart:
            self.output.emit("failed to start process\n")
            self._cleanup()
            self.finished.emit(-1, "failed")

    def _on_timeout(self) -> None:
        self._timed_out = True
        self.output.emit(f"\n[timed out after {self.timeout}s]\n")
        self.kill()


class RichPage(QWebEngineView):
    ready = Signal()                  # page loaded
    bridge_ready = Signal()           # QWebChannel connected (JS -> Python events flow)
    event = Signal(str, object)       # (name, payload) from the page / widgets
    actionRequested = Signal(str, str)
    streaming = Signal(bool)
    theme_changed = Signal(str)

    def __init__(self, parent=None, *, assets_dir: Optional[str] = None, theme: str = "auto"):
        super().__init__(parent)
        global _DL_CONNECTED
        self._p = _Page(self)
        self._p.owner = self
        self.setPage(self._p)
        st = self.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        if not _DL_CONNECTED:
            self._p.profile().downloadRequested.connect(_on_download)
            _DL_CONNECTED = True

        self._handlers: dict[str, tuple[Callable, bool]] = {}
        self._queue: list[Callable] = []
        self._buf: list[str] = []
        self._ready = False
        self._streaming = False
        self._worker: Optional[StreamWorker] = None
        self.shell: Optional[ShellSession] = None
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(16)
        self._flush_timer.timeout.connect(self._flush)

        self._bridge = _Bridge(self)
        self._bridge.message.connect(self._on_message)
        self._channel = QWebChannel(self)
        self._channel.registerObject("bridge", self._bridge)
        self._p.setWebChannel(self._channel)
        self._inject_webchannel_js()

        self.loadFinished.connect(self._loaded)
        html = _build_html(assets_dir)
        if len(html.encode("utf-8")) > 1_800_000:          # setHtml is capped at 2 MB; inlined offline libs can exceed it
            self._tmpdir = tempfile.mkdtemp(prefix="rich_page_")
            path = os.path.join(self._tmpdir, "index.html")
            Path(path).write_text(html, encoding="utf-8")
            self.load(QUrl.fromLocalFile(path))
        else:
            self.setHtml(html, QUrl("https://rich.local/"))   # https origin: CDN scripts + clipboard work
        self.set_theme(theme)

    def contextMenuEvent(self, event):  # noqa: N802
        if not self.property("_viewer_native_text_services"):
            super().contextMenuEvent(event)
            return
        self._create_viewer_context_menu().exec(event.globalPos())

    def _create_viewer_context_menu(self) -> QMenu:
        selected_text = self.selectedText()
        menu = QMenu(self)
        _add_viewer_core_actions(menu, self.page())
        services_menu = _add_viewer_selection_actions(menu, selected_text)
        if services_menu is not None:
            services_menu.setParent(menu)
        return menu

    # ---- plumbing
    def _inject_webchannel_js(self) -> None:
        f = QFile(":/qtwebchannel/qwebchannel.js")
        if not f.open(QIODevice.OpenModeFlag.ReadOnly):
            return
        src = bytes(f.readAll()).decode("utf-8")
        f.close()
        s = QWebEngineScript()
        s.setName("qwebchannel")
        s.setSourceCode(src)
        s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        s.setRunsOnSubFrames(False)
        self._p.scripts().insert(s)

    def _loaded(self, ok: bool) -> None:
        self._ready = ok
        for fn in self._queue:
            fn()
        self._queue.clear()
        if ok:
            self.ready.emit()

    def _run(self, js: str, cb: Optional[Callable] = None) -> None:
        def go():
            self._p.runJavaScript(js, cb) if cb else self._p.runJavaScript(js)
        go() if self._ready else self._queue.append(go)

    def _js(self, fn: str, *args, cb: Optional[Callable] = None) -> None:
        self._run(f"window.rich.{fn}({','.join(_dumps(a) for a in args)})", cb)

    def _call(self, fn: str, *args) -> None:               # preserves ordering with buffered stream chunks
        self._flush()
        self._js(fn, *args)

    def _flush(self) -> None:
        if self._buf:
            chunk, self._buf = "".join(self._buf), []
            self._js("push", chunk)

    def _set_streaming(self, on: bool) -> None:
        if on != self._streaming:
            self._streaming = on
            self.streaming.emit(on)

    @property
    def is_streaming(self) -> bool:
        return self._streaming

    def _on_message(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "ready":
            self.bridge_ready.emit()
        elif t == "event":
            name, data = str(msg.get("name", "")), msg.get("data")
            if name == "theme":
                mode = (data or {}).get("mode", "light")
                self._p.setBackgroundColor(QColor("#141417" if mode == "dark" else "#ffffff"))
                self.theme_changed.emit(mode)
            else:
                self.event.emit(name, data)
        elif t == "call":
            self._handle_call(msg)

    def _handle_call(self, msg: dict) -> None:
        cid, name, origin = msg.get("id"), str(msg.get("name", "")), msg.get("origin", "page")
        try:
            entry = self._handlers.get(name)
            if not entry:
                raise LookupError(f"unknown handler '{name}'")
            fn, widget_ok = entry
            if origin == "widget" and not widget_ok:
                raise PermissionError(f"'{name}' is not available to widgets")
            self._js("resolve", cid, True, fn(msg.get("args")))
        except Exception as e:
            self._js("resolve", cid, False, f"{type(e).__name__}: {e}")

    # ---- handlers (Python callable from the page)
    def register(self, name: str, fn: Optional[Callable] = None, *, widget: bool = False):
        def deco(f):
            self._handlers[name] = (f, widget)
            return f
        return deco(fn) if fn else deco

    # ---- messages & streaming
    def add_user(self, text: str, attachments: Optional[list] = None) -> str:
        mid = "u" + uuid.uuid4().hex[:8]
        self._call("user", text, attachments or [], mid)
        return mid

    def add_message(self, markdown: str, role: str = "assistant") -> str:
        mid = "m" + uuid.uuid4().hex[:8]
        self._call("add", markdown, role, mid)
        return mid

    def begin(self, msg_id: Optional[str] = None) -> str:
        msg_id = msg_id or "m" + uuid.uuid4().hex[:8]
        self._call("begin", msg_id)
        self._set_streaming(True)
        return msg_id

    def stream(self, chunk: str) -> None:
        if chunk:
            self._buf.append(chunk)
            if not self._flush_timer.isActive():
                self._flush_timer.start()

    def end(self) -> None:
        self._call("end")
        self._set_streaming(False)

    def stream_from(self, source, *, msg_id: Optional[str] = None) -> StreamWorker:
        """source: iterable of str, or a zero-arg callable returning one (runs on a worker thread)."""
        self.stop_stream()
        self.begin(msg_id)
        w = StreamWorker(source, self)
        w.chunk.connect(self.stream)
        w.failed.connect(lambda m: self.stream(f"\n\n> [!DANGER]\n> {m}\n"))
        w.finished.connect(lambda w=w: self._worker_done(w))
        self._worker = w
        w.start()
        return w

    def _worker_done(self, w: StreamWorker) -> None:
        if self._worker is w:
            self._worker = None
            self.end()
        w.deleteLater()

    def stop_stream(self) -> None:
        w, self._worker = self._worker, None
        if w:
            w.stop()
            try:
                w.chunk.disconnect(self.stream)
            except (TypeError, RuntimeError):
                pass
            self.end()

    def replace(self, msg_id: str, markdown: str) -> None: self._call("replace", msg_id, markdown)
    def remove(self, msg_id: str) -> None: self._call("remove", msg_id)
    def clear(self) -> None: self._call("clear")
    def scroll_to_bottom(self) -> None: self._call("scrollBottom")
    def set_stream_mode(self, instant: bool) -> None: self._call("speed", bool(instant))
    def set_theme(self, mode: str) -> None: self._call("theme", mode)       # "auto" | "light" | "dark"
    def push_to_widgets(self, name: str, data: Any = None) -> None: self._call("dispatch", name, data)

    # ---- state
    def get_messages(self, callback: Callable[[list], None]) -> None:
        self._flush()
        self._js("state", cb=callback)

    def load_messages(self, items: list) -> None:
        self._call("load", items)

    # ---- shell integration
    def attach_shell(self, shell: ShellSession) -> ShellSession:
        """Streams a shell's output into this page as a live ``terminal`` block."""
        self.shell = shell
        shell.started.connect(lambda label: (self.begin(), self.stream(f"{_FENCE}terminal\n$ {_fence_safe(label.splitlines()[0] if label else '')}\n")))
        shell.output.connect(lambda text: self.stream(_fence_safe(text)))
        shell.finished.connect(lambda code, state: (self.stream(f"\n[{'exit ' + str(code) if state == 'ok' else state}]\n{_FENCE}\n"), self.end()))
        return shell

    # ---- search / exports
    def find(self, text: str, backwards: bool = False) -> None:
        if not text:
            self._p.findText("")
        elif backwards:
            self._p.findText(text, QWebEnginePage.FindFlag.FindBackward)
        else:
            self._p.findText(text)

    def export_markdown(self) -> None:
        self._flush()
        self._run("window.rich.markdown()", lambda t: self._save_text(t, "conversation.md", "Markdown (*.md)"))

    def export_html(self) -> None:
        self._flush()
        self._run("window.rich.staticHtml()", lambda t: self._save_text(t, "conversation.html", "HTML (*.html)"))

    def export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", os.path.expanduser("~/conversation.pdf"), "PDF (*.pdf)")
        if path:
            self._p.printToPdf(path)

    def _save_text(self, text: Optional[str], name: str, flt: str) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save", os.path.join(os.path.expanduser("~"), name), flt)
        if path and text is not None:
            Path(path).write_text(text, encoding="utf-8")


# ======================================================================================================
# Workspace shell: tabs + composer + commands
# ======================================================================================================
def _qss(dark: bool) -> str:
    bg, fg, card, border, accent = (("#141417", "#ececf2", "#1d1d22", "#33333b", "#8097ff") if dark
                                    else ("#ffffff", "#1c1c21", "#f6f6f9", "#e0e0e7", "#4c6ef5"))
    return (f"QWidget{{background:{bg};color:{fg};}}"
            f"QPlainTextEdit,QLineEdit{{background:{card};border:1px solid {border};border-radius:10px;padding:6px 8px;selection-background-color:{accent};}}"
            f"QPushButton,QToolButton{{background:{card};border:1px solid {border};border-radius:10px;padding:6px 12px;}}"
            f"QPushButton:hover,QToolButton:hover{{border-color:{accent};}}QPushButton:disabled{{color:#888;}}"
            f"QToolButton::menu-indicator{{image:none;}}QTabWidget::pane{{border:0;}}"
            f"QTabBar::tab{{background:{card};border:1px solid {border};border-bottom:0;border-top-left-radius:8px;border-top-right-radius:8px;padding:6px 14px;margin-right:2px;}}"
            f"QTabBar::tab:selected{{background:{bg};color:{accent};}}"
            f"QMenu{{background:{card};border:1px solid {border};}}QMenu::item{{padding:6px 18px;}}QMenu::item:selected{{background:{accent};color:#fff;}}"
            f"QLabel#status{{color:#888;}}")


class _Composer(QPlainTextEdit):
    submitted = Signal()
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setPlaceholderText("Message\u2026  Enter = send \u00b7 Shift+Enter = newline \u00b7 /help \u00b7 !shell command \u00b7 drop files to attach")
        self.setFixedHeight(56)
        self.textChanged.connect(self._fit)

    def _fit(self) -> None:
        self.setFixedHeight(max(56, min(160, int(self.document().size().height()) + 14)))

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e) -> None:
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragEnterEvent(e)

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragMoveEvent(e)

    def dropEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            self.files_dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class RichWorkspace(QWidget):
    """Tabbed chat/workspace shell around RichPage.

    responder(page, text, attachments) -> iterable[str]   (runs on a worker thread; stream tokens)
    """
    prompted = Signal(object, str, list)            # (page, text, attachments)
    eventEmitted = Signal(object, str, object)      # (page, name, payload) for every page event

    def __init__(self, parent=None, *, root: Optional[str] = None, assets_dir: Optional[str] = None,
                 responder: Optional[Callable] = None, theme: str = "auto"):
        super().__init__(parent)
        self.setWindowTitle("Rich workspace")
        self.resize(1040, 860)
        self.root, self.assets_dir, self.responder = root or os.getcwd(), assets_dir, responder
        self._theme = theme
        self._handlers: dict[str, tuple[Callable, bool]] = {}
        self._last: dict[RichPage, tuple[str, list]] = {}
        self._shells: dict[RichPage, ShellSession] = {}
        self._atts: list[dict] = []
        self._zoom = 1.0
        self.commands: dict[str, tuple[Callable, str]] = {}

        # toolbar
        bar = QHBoxLayout()
        new_b = QPushButton("+ Tab")
        new_b.clicked.connect(lambda: self.new_page())
        theme_b = QPushButton("Theme")
        theme_b.clicked.connect(self._cycle_theme)
        exp = QToolButton()
        exp.setText("Export \u25be")
        exp.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        m = QMenu(exp)
        m.addAction("Markdown\u2026", lambda: self.current_page().export_markdown())
        m.addAction("HTML\u2026", lambda: self.current_page().export_html())
        m.addAction("PDF\u2026", lambda: self.current_page().export_pdf())
        m.addSeparator()
        m.addAction("Save workspace\u2026", self._save_dialog)
        m.addAction("Load workspace\u2026", self._load_dialog)
        exp.setMenu(m)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find in page (Ctrl+F)")
        self.search.setMaximumWidth(240)
        self.search.textChanged.connect(lambda t: self.current_page().find(t))
        self.search.returnPressed.connect(lambda: self.current_page().find(self.search.text()))
        for w in (new_b, theme_b, exp):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.search)

        # tabs
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBarDoubleClicked.connect(self._rename_tab)
        self.tabs.currentChanged.connect(lambda _: self._refresh_busy())

        # composer
        self.composer = _Composer()
        self.composer.submitted.connect(self._submit_from_composer)
        self.composer.files_dropped.connect(self.attach_files)
        self.send_b, self.stop_b = QPushButton("Send"), QPushButton("Stop")
        attach_b = QPushButton("\U0001F4CE")
        attach_b.setToolTip("Attach files")
        attach_b.clicked.connect(self._pick_files)
        self.send_b.clicked.connect(self._submit_from_composer)
        self.stop_b.clicked.connect(self._stop)
        self.stop_b.setEnabled(False)
        side = QVBoxLayout()
        side.addWidget(self.send_b)
        side.addWidget(self.stop_b)
        row = QHBoxLayout()
        row.addWidget(attach_b, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.composer, 1)
        row.addLayout(side)
        self.att_label = QLabel()
        self.att_label.setObjectName("status")
        self.att_label.hide()
        self.status = QLabel()
        self.status.setObjectName("status")

        lay = QVBoxLayout(self)
        lay.addLayout(bar)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.att_label)
        lay.addLayout(row)
        lay.addWidget(self.status)

        for seq, fn in (("Ctrl+T", lambda: self.new_page()), ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
                        ("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll())), ("Ctrl+L", lambda: self.current_page().clear()),
                        ("Ctrl+=", lambda: self.set_zoom(self._zoom + .1)), ("Ctrl+-", lambda: self.set_zoom(self._zoom - .1)),
                        ("Ctrl+0", lambda: self.set_zoom(1.0))):
            QShortcut(QKeySequence(seq), self).activated.connect(fn)

        self._register_builtin_commands()
        self._apply_qt_theme()
        self.new_page("Chat")

    # ---- pages
    def current_page(self) -> RichPage:
        return self.tabs.currentWidget()

    def pages(self) -> list:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def new_page(self, title: str = "Chat") -> RichPage:
        page = RichPage(self, assets_dir=self.assets_dir, theme=self._theme)
        page.setZoomFactor(self._zoom)
        for name, (fn, w) in self._handlers.items():
            page.register(name, fn, widget=w)
        page.event.connect(lambda n, d, p=page: self._on_event(p, n, d))
        page.streaming.connect(lambda _s: self._refresh_busy())
        self.tabs.setCurrentIndex(self.tabs.addTab(page, title))
        return page

    def close_tab(self, i: int) -> None:
        page = self.tabs.widget(i)
        if page is None:
            return
        page.stop_stream()
        sh = self._shells.pop(page, None)
        if sh:
            sh.kill()
        self.tabs.removeTab(i)
        page.deleteLater()
        if self.tabs.count() == 0:
            self.new_page()

    def _rename_tab(self, i: int) -> None:
        if i < 0:
            return
        name, ok = QInputDialog.getText(self, "Rename tab", "Title:", text=self.tabs.tabText(i))
        if ok and name.strip():
            self.tabs.setTabText(i, name.strip())

    def register(self, name: str, fn: Callable, *, widget: bool = False) -> None:
        """Expose a Python handler to every page (present and future). widget=True lets sandboxed widgets call it."""
        self._handlers[name] = (fn, widget)
        for p in self.pages():
            p.register(name, fn, widget=widget)

    def command(self, name: str, help: str = ""):
        """Decorator: @ws.command('echo', 'repeat text') def _(ws, page, args): ..."""
        def deco(fn):
            self.commands[name.lower()] = (fn, help)
            return fn
        return deco

    # ---- theme / zoom
    def set_theme(self, mode: str) -> None:
        self._theme = mode
        for p in self.pages():
            p.set_theme(mode)
        self._apply_qt_theme()

    def _apply_qt_theme(self) -> None:
        dark = self._theme == "dark" or (self._theme == "auto" and QApplication.palette().window().color().lightness() < 128)
        self.setStyleSheet(_qss(dark))

    def _cycle_theme(self) -> None:
        order = ["auto", "light", "dark"]
        self.set_theme(order[(order.index(self._theme) + 1) % 3])
        self.current_page().add_message(f"Theme: **{self._theme}**", role="system")

    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.5, min(2.5, z))
        for p in self.pages():
            p.setZoomFactor(self._zoom)

    # ---- shell
    def shell_for(self, page: RichPage) -> ShellSession:
        sh = self._shells.get(page)
        if sh is None:
            sh = ShellSession(cwd=self.root, parent=self)
            page.attach_shell(sh)
            sh.started.connect(lambda _l: self._refresh_busy())
            sh.finished.connect(lambda *_: self._refresh_busy())
            self._shells[page] = sh
        return sh

    def run_shell(self, page: RichPage, command: str) -> None:
        sh = self.shell_for(page)
        if sh.running:
            page.add_message("A command is already running (Stop to cancel).", role="system")
        elif command:
            sh.run(command)

    def _run_code(self, page: RichPage, data: dict) -> None:
        lang, code = str(data.get("lang", "")), str(data.get("code", ""))
        box = QMessageBox(self)
        box.setWindowTitle("Run code?")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"Run this {lang} snippet on your machine?\nWorking directory: {self.shell_for(page).cwd}")
        box.setDetailedText(code)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        sh = self.shell_for(page)
        if sh.running:
            page.add_message("A command is already running (Stop to cancel).", role="system")
        else:
            sh.run_code(lang, code)

    # ---- prompting
    def submit_text(self, page: RichPage, text: str, atts: Optional[list] = None) -> None:
        atts = atts or []
        shown = [{"name": a["name"], "mime": a.get("mime", ""), "b64": a.get("b64")} for a in atts]
        page.add_user(text, shown)
        self._dispatch(page, text, atts)

    def _dispatch(self, page: RichPage, text: str, atts: list, msg_id: Optional[str] = None) -> None:
        self._last[page] = (text, atts)
        self.prompted.emit(page, text, atts)
        if self.responder:
            r = self.responder
            page.stream_from(lambda: r(page, text, atts), msg_id=msg_id)

    def _submit_from_composer(self) -> None:
        page, text = self.current_page(), self.composer.toPlainText().strip()
        if not text and not self._atts:
            return
        self.composer.clear()
        if text.startswith("!"):
            self.run_shell(page, text[1:].strip())
            return
        if text.startswith("/"):
            name, _, rest = text[1:].partition(" ")
            cmd = self.commands.get(name.lower())
            if cmd:
                cmd[0](self, page, rest.strip())
                return
        atts, self._atts = self._atts, []
        self._update_att_label()
        self.submit_text(page, text, atts)

    def _stop(self) -> None:
        page = self.current_page()
        page.stop_stream()
        sh = self._shells.get(page)
        if sh and sh.running:
            sh.kill()

    def _refresh_busy(self) -> None:
        page = self.current_page()
        if page is None:
            return
        sh = self._shells.get(page)
        busy = page.is_streaming or bool(sh and sh.running)
        self.stop_b.setEnabled(busy)
        self.status.setText(("\u25cf working\u2026   " if busy else "") + f"cwd: {sh.cwd if sh else self.root}")

    # ---- page events -> actions
    def _on_event(self, page: RichPage, name: str, data: Any) -> None:
        data = data if isinstance(data, dict) else {}
        if name == "choice":
            self.submit_text(page, str(data.get("label") or data.get("value") or ""))
        elif name == "form_submit":
            self.submit_text(page, "Form submitted:\n```json\n" + json.dumps(data.get("values", {}), indent=2, ensure_ascii=False) + "\n```")
        elif name == "prompt" and data.get("text"):
            self.submit_text(page, str(data["text"]))
        elif name == "code_run":
            self._run_code(page, data)
        elif name == "regenerate":
            last = self._last.get(page)
            if last:
                self._dispatch(page, last[0], last[1], msg_id=data.get("id"))
        elif name == "open_url" and data.get("url"):
            _open_external(QUrl(str(data["url"])))
        self.eventEmitted.emit(page, name, data)

    # ---- attachments
    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Attach files")
        if files:
            self.attach_files(files)

    def attach_files(self, paths: list) -> None:
        for p in paths:
            try:
                size = os.path.getsize(p)
                mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
                att = {"name": os.path.basename(p), "mime": mime, "path": p, "size": size}
                if mime.startswith("image/") and size <= 6_000_000:
                    att["b64"] = base64.b64encode(Path(p).read_bytes()).decode()
                elif size <= 200_000:
                    try:
                        att["text"] = Path(p).read_text(encoding="utf-8")
                    except (UnicodeDecodeError, OSError):
                        pass
                self._atts.append(att)
            except OSError:
                continue
        self._update_att_label()

    def _update_att_label(self) -> None:
        self.att_label.setVisible(bool(self._atts))
        self.att_label.setText("\U0001F4CE " + ", ".join(a["name"] for a in self._atts) + "   (/detach to clear)")

    # ---- save / load
    def save_workspace(self, path: str) -> None:
        pages = self.pages()
        out: list = [None] * len(pages)
        left = [len(pages)]

        def make(i):
            def cb(msgs):
                out[i] = {"title": self.tabs.tabText(self.tabs.indexOf(pages[i])), "messages": msgs or []}
                left[0] -= 1
                if left[0] == 0:
                    Path(path).write_text(json.dumps({"version": 1, "tabs": out}, indent=2, ensure_ascii=False), encoding="utf-8")
                    self.status.setText(f"saved {path}")
            return cb
        for i, p in enumerate(pages):
            p.get_messages(make(i))

    def load_workspace(self, path: str) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for i in reversed(range(self.tabs.count())):
            page = self.tabs.widget(i)
            page.stop_stream()
            self.tabs.removeTab(i)
            page.deleteLater()
        for t in data.get("tabs", []) or [{"title": "Chat", "messages": []}]:
            self.new_page(t.get("title", "Chat")).load_messages(t.get("messages", []))

    def _save_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save workspace", os.path.expanduser("~/workspace.json"), "JSON (*.json)")
        if path:
            self.save_workspace(path)

    def _load_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load workspace", os.path.expanduser("~"), "JSON (*.json)")
        if path:
            self.load_workspace(path)

    # ---- built-in slash commands
    def _register_builtin_commands(self) -> None:
        c = self.command
        c("help", "list commands")(lambda ws, p, a: p.add_message(
            "**Commands**\n\n" + "\n".join(f"- `/{n}` \u2014 {h}" for n, (_, h) in sorted(ws.commands.items()))
            + "\n- `!<cmd>` \u2014 run a shell command and stream its output", role="system"))
        c("clear", "clear this tab")(lambda ws, p, a: p.clear())
        c("new", "new tab: /new [title]")(lambda ws, p, a: ws.new_page(a or "Chat"))
        c("close", "close this tab")(lambda ws, p, a: ws.close_tab(ws.tabs.currentIndex()))
        c("theme", "auto | light | dark")(lambda ws, p, a: ws.set_theme(a if a in ("auto", "light", "dark") else ws._theme))
        c("zoom", "set zoom, e.g. /zoom 1.2")(lambda ws, p, a: ws.set_zoom(float(a or 1)))
        c("speed", "instant | smooth streaming")(lambda ws, p, a: [pg.set_stream_mode(a == "instant") for pg in ws.pages()])
        c("sh", "run a shell command: /sh ls -la")(lambda ws, p, a: ws.run_shell(p, a))
        c("detach", "clear pending attachments")(lambda ws, p, a: (ws._atts.clear(), ws._update_att_label()))
        c("export", "md | html | pdf")(lambda ws, p, a: {"html": p.export_html, "pdf": p.export_pdf}.get(a, p.export_markdown)())
        c("save", "save workspace: /save [file.json]")(lambda ws, p, a: ws.save_workspace(a) if a else ws._save_dialog())
        c("load", "load workspace: /load [file.json]")(lambda ws, p, a: ws.load_workspace(a) if a else ws._load_dialog())

        def cd(ws, p, a):
            sh = ws.shell_for(p)
            target = Path(a).expanduser() if a else Path.home()
            target = target if target.is_absolute() else Path(sh.cwd) / target
            if target.is_dir():
                sh.cwd = str(target.resolve())
                p.add_message(f"cwd \u2192 `{sh.cwd}`", role="system")
                ws._refresh_busy()
            else:
                p.add_message(f"Not a directory: `{target}`", role="system")
        c("cd", "change shell directory")(cd)

    def closeEvent(self, e) -> None:
        for p in self.pages():
            p.stop_stream()
        for sh in self._shells.values():
            sh.kill()
        super().closeEvent(e)


# ======================================================================================================
# Demo
# ======================================================================================================
_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 120"><defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#4c6ef5"/>'
        '<stop offset="1" stop-color="#12b886"/></linearGradient></defs><rect width="320" height="120" rx="16" fill="url(#g)"/>'
        '<text x="160" y="70" font-size="26" fill="#fff" text-anchor="middle" font-family="sans-serif">inline SVG image</text></svg>')
_SVG_URI = "data:image/svg+xml;base64," + base64.b64encode(_SVG.encode()).decode()

SECTIONS = {
    "chart": r'''```chart
{"type":"bar","title":"Revenue vs. cost","data":{"labels":["Jan","Feb","Mar","Apr","May","Jun"],
 "datasets":[{"label":"Revenue","data":[12,19,15,25,32,41]},{"label":"Cost","data":[8,11,13,14,18,20]}]}}
```
''',
    "shell": r'''Here is a snippet. The **▶ Run** button asks for confirmation, then streams output into a terminal block:

```bash
echo "hello from the shell"; uname -a; ls | head -5
```
''',
    "diagram": r'''```mermaid
flowchart LR
  UI[RichPage] <-->|QWebChannel| PY[Python handlers]
  PY --> SH[ShellSession]
  PY --> LLM[StreamWorker]
  UI --> W[Sandboxed widgets]
  W -->|rich.call| PY
```
''',
}

SAMPLE = r'''# Workspace demo

Rich text with **bold**, *italic*, `code`, ==highlights==, <kbd>Ctrl</kbd>+<kbd>K</kbd>, and math like $E=mc^2$.

$$\int_0^\infty e^{-x^2}\,dx=\frac{\sqrt\pi}{2}$$

```thinking
The user wants a tour. I'll show metrics, a chart, a table, a diagram, a form, then live widgets.
```

```metrics
[{"label":"Revenue","value":"41.2","unit":"k","delta":"+12%"},{"label":"Churn","value":"2.1","unit":"%","delta":"-0.4%"},{"label":"NPS","value":"63","delta":"+5"}]
```

> [!TIP]
> Tables have a **Chart** button, code has **Tree** (JSON) and **Run** (shell/python), and every card can **Expand**.

```chart
{"type":"line","title":"Revenue vs. cost","data":{"labels":["Jan","Feb","Mar","Apr","May","Jun"],
 "datasets":[{"label":"Revenue","data":[12,19,15,25,32,41]},{"label":"Cost","data":[8,11,13,14,18,20]}]}}
```

| Region | Q1 | Q2 | Growth |
|---|---:|---:|---:|
| EMEA | 120 | 150 | 25% |
| APAC | 90 | 140 | 56% |
| AMER | 200 | 210 | 5% |

```steps
[{"title":"Collect data","status":"done"},{"title":"Analyse","status":"active","detail":"3 of 5 sources"},{"title":"Publish","status":"pending"}]
```

```mermaid
flowchart LR
  A[Note] --> B{AI}
  B -->|summarize| C[Summary]
  B -->|extract| D[Tasks]
```

```form
{"title":"Run a report","fields":[{"name":"region","label":"Region","type":"select","options":["EMEA","APAC","AMER"]},
{"name":"top","label":"Top N","type":"range","min":1,"max":20,"default":5},{"name":"email","label":"Email me","type":"checkbox"}],"submit":"Run"}
```

```choices
{"prompt":"Where next?","options":["Show a chart","Run a shell command","Explain the architecture diagram"]}
```

```diff
@@ -1,3 +1,3 @@
 def fib(n):
-    return n
+    return n if n < 2 else fib(n-1) + fib(n-2)
```

```terminal
<ESC>[1;32mPASS<ESC>[0m tests/test_core.py  <ESC>[2m(0.12s)<ESC>[0m
<ESC>[1;31mFAIL<ESC>[0m tests/test_io.py    <ESC>[33m1 warning<ESC>[0m
<ESC>[38;5;208mcustom 256-colour text<ESC>[0m
```

```jsonview
{"name":"rich_workspace","features":["streaming","artifacts","bridge"],"limits":{"widgets":"sandboxed","code":"confirm before run"}}
```

```tabs
[{"title":"Python","markdown":"```python\nprint('hi')\n```"},{"title":"Notes","markdown":"- tabs render nested markdown\n- including **cards**"}]
```

```image
[{"src":"<SVGURI>","alt":"gradient","caption":"data: URIs and https images work"}]
```

Two widgets: one calls a Python handler, one receives live pushes from Python.

```widget
<button id="b">Ask Python for the time</button> <b id="o"></b>
<script>b.onclick=async()=>{o.textContent=(await rich.call("app.time")).iso}</script>
```

```widget
Live clock pushed from Python: <b id="c">…</b>
<script>rich.on("tick",d=>c.textContent=d.t)</script>
```

- [x] Streams smoothly
- [x] Talks to Python and the shell
- [ ] Your app goes here
'''.replace("<ESC>", "\x1b").replace("<SVGURI>", _SVG_URI)


def fake_llm(page, text, atts):
    t = text.lower()
    body = (SECTIONS["chart"] if "chart" in t else SECTIONS["shell"] if ("shell" in t or "command" in t)
            else SECTIONS["diagram"] if ("architecture" in t or "diagram" in t) else SAMPLE)
    if atts:
        body = "Received: " + ", ".join(f"`{a['name']}`" for a in atts) + "\n\n" + body
    pos = 0
    while pos < len(body):
        n = random.randint(3, 16)
        yield body[pos:pos + n]
        pos += n
        time.sleep(0.012)


def main() -> None:
    app = QApplication(sys.argv)
    ws = RichWorkspace(responder=fake_llm)
    ws.register("app.time", lambda a: {"iso": time.strftime("%Y-%m-%d %H:%M:%S")}, widget=True)
    timer = QTimer(ws)
    timer.timeout.connect(lambda: ws.current_page().push_to_widgets("tick", {"t": time.strftime("%H:%M:%S")}))
    timer.start(1000)
    ws.current_page().add_message("**Welcome.** Type anything (try *demo*), `/help`, or `!ls`. Drop files on the composer to attach them.", role="system")
    ws.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
