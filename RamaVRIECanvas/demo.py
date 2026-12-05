"""Standalone demonstration content and launcher for RichWorkspace."""
from __future__ import annotations

import base64
import random
import sys
import time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .workspace import RichWorkspace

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
