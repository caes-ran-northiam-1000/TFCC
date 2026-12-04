"""Rama Code Transcript Formatter engine — extracted core.

Stdlib-only: MixedContentParser heuristically splits prose/code and
classifies fenced or unfenced code blocks with language guessing.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional


@dataclass
class Segment:
    """A consecutive text or code segment extracted from the pasted input."""

    kind: str  # "text" or "code"
    text: str
    language: str = "text"
    explicit_fence: bool = False


LANGUAGE_NAMES = {
    "py": "Python", "python": "Python",
    "js": "JavaScript", "javascript": "JavaScript", "jsx": "JavaScript",
    "ts": "TypeScript", "typescript": "TypeScript", "tsx": "TypeScript",
    "java": "Java", "c": "C", "h": "C", "cpp": "C++", "c++": "C++", "hpp": "C++",
    "cs": "C#", "csharp": "C#", "go": "Go", "golang": "Go",
    "rs": "Rust", "rust": "Rust", "sql": "SQL", "sh": "Bash", "bash": "Bash",
    "zsh": "Bash", "shell": "Bash", "html": "HTML", "xml": "XML", "css": "CSS",
    "json": "JSON", "yaml": "YAML", "yml": "YAML", "toml": "TOML",
    "ps1": "PowerShell", "powershell": "PowerShell", "rb": "Ruby", "ruby": "Ruby",
    "php": "PHP", "swift": "Swift", "kt": "Kotlin", "kotlin": "Kotlin",
    "r": "R", "matlab": "MATLAB", "text": "Text", "txt": "Text",
}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w.+#-]*)?.*$")

# These are intentionally lightweight signals, not a full parser or compiler.
CODE_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("Python", re.compile(r"^\s*(?:from\s+[\w.]+\s+import\b|import\s+[\w.]+|async\s+def\b|def\s+\w+\s*\(|class\s+\w+\b|if\s+.*:\s*$|elif\s+.*:\s*$|else\s*:\s*$|for\s+.+\s+in\s+.+:\s*$|while\s+.+:\s*$|try\s*:\s*$|except\b.*:\s*$|finally\s*:\s*$|with\s+.+:\s*$|return\b|yield\b|raise\b|assert\b|pass\s*$|break\s*$|continue\s*$|@\w+|print\s*\(|if\s+__name__\s*==)", re.I), 3.0),
    ("JavaScript", re.compile(r"^\s*(?:const\s+\w+|let\s+\w+|var\s+\w+|function\s+\w+|async\s+function|export\s+(?:default|const|function|class)|import\s+.+\s+from\s+|console\.(?:log|error|warn)|document\.|window\.|require\s*\(|module\.exports|return\s+.+;)", re.I), 3.0),
    ("TypeScript", re.compile(r"^\s*(?:interface\s+\w+|type\s+\w+\s*=|enum\s+\w+|public\s+|private\s+|readonly\s+|const\s+\w+\s*:\s*[A-Z])"), 3.2),
    ("Bash", re.compile(r"^\s*(?:\$\s+|sudo\s+|pip3?\s+install\b|python\s+[-\w.]|python3\s+|npm\s+(?:install|run|init)|npx\s+|yarn\s+|pnpm\s+|git\s+(?:clone|pull|push|checkout|commit|status)|docker\s+|kubectl\s+|curl\s+|wget\s+|cd\s+\S+|mkdir\s+|chmod\s+|export\s+\w+=)", re.I), 3.2),
    ("SQL", re.compile(r"^\s*(?:SELECT\b|INSERT\s+INTO\b|UPDATE\s+\w+\s+SET\b|DELETE\s+FROM\b|CREATE\s+(?:TABLE|DATABASE|INDEX|VIEW)\b|ALTER\s+TABLE\b|DROP\s+(?:TABLE|DATABASE)\b|JOIN\s+\w+\b|WHERE\s+.+)", re.I), 3.1),
    ("Java", re.compile(r"^\s*(?:public\s+(?:static\s+)?(?:class|interface|enum|void|int|String)|protected\s+|private\s+|System\.out\.print|package\s+[\w.]+;|import\s+[\w.]+;)") , 3.0),
    ("C++", re.compile(r"^\s*(?:#include\s*<|using\s+namespace\s+std|int\s+main\s*\(|std::|cout\s*<<|cin\s*>>)") , 3.1),
    ("C", re.compile(r"^\s*(?:#include\s*[<\"]|int\s+main\s*\(|printf\s*\(|scanf\s*\(|\w+\s+\w+\s*\([^;]*\)\s*\{)") , 2.8),
    ("Go", re.compile(r"^\s*(?:package\s+main|import\s+\(|func\s+\w+\s*\(|fmt\.(?:Print|Printf|Println))"), 3.1),
    ("Rust", re.compile(r"^\s*(?:fn\s+\w+\s*\(|let\s+mut\s+|use\s+[\w:]+;|impl\s+\w+|println!\s*\(|pub\s+fn\b)"), 3.1),
    ("HTML", re.compile(r"^\s*</?[A-Za-z][^>]*>\s*$"), 2.8),
    ("JSON", re.compile(r'^\s*"[^"\n]+"\s*:\s*(?:\{|\[|"|true\b|false\b|null\b|-?\d)'), 2.4),
    ("YAML", re.compile(r"^\s*[A-Za-z_][\w.-]*\s*:\s*(?:\S.*)?$"), 1.9),
    ("CSS", re.compile(r"^\s*(?:[.#][\w-]+|[A-Za-z][\w-]*)\s*\{\s*$|^\s*[\w-]+\s*:\s*[^:;]+;\s*$"), 2.5),
    ("PowerShell", re.compile(r"^\s*(?:\$\w+\s*=|Write-Host\b|Get-\w+\b|Set-\w+\b|New-\w+\b)"), 2.8),
    ("Ruby", re.compile(r"^\s*(?:def\s+\w+|puts\s+|require\s+['\"]|end\s*$)"), 2.5),
    ("PHP", re.compile(r"^\s*(?:<\?php|\$\w+\s*=|echo\s+|function\s+\w+\s*\()"), 2.8),
]

GENERAL_CODE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"=>|===|!==|\+=|-=|\*=|/=|:=|&&|\|\|"),
    re.compile(r"^\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*(?:=|\+=|-=|\*=|/=)\s*\S"),
    re.compile(r"^\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*\([^\n]*\)\s*;?\s*$"),
    re.compile(r"^\s*[{}\[\]()]\s*[,;]?\s*$"),
    re.compile(r"^\s*\}\s*[),;]?\s*$"),
    re.compile(r"^\s*#include\b|^\s*#!"),
]


class MixedContentParser:
    """Split pasted content into prose and code segments using simple heuristics."""

    @staticmethod
    def normalize_language(label: str) -> str:
        key = (label or "").strip().lower()
        return LANGUAGE_NAMES.get(key, label.strip() if label.strip() else "Text")

    @staticmethod
    def line_signals(line: str) -> tuple[float, Optional[str]]:
        stripped = line.strip()
        if not stripped:
            return 0.0, None
        best_score = 0.0
        best_language: Optional[str] = None
        for language, pattern, weight in CODE_PATTERNS:
            if pattern.search(line):
                if weight > best_score:
                    best_score, best_language = weight, language
        for pattern in GENERAL_CODE_PATTERNS:
            if pattern.search(line):
                if best_score < 2.1:
                    best_score = max(best_score, 2.1)
        # Indented lines are a useful signal, but prose quotations are common,
        # so indentation alone is not enough to classify a whole paragraph.
        if len(line) - len(line.lstrip(" ")) >= 4:
            best_score = max(best_score, 1.25)
        # Common code comments are supporting evidence rather than proof.
        if stripped.startswith(("//", "/*", "* ", "# ")) and len(stripped.split()) < 12:
            best_score = max(best_score, 1.1)
        # A natural-language sentence is less likely to be code.
        if re.match(r"^[A-Z][^;{}]*\s+[a-zA-Z]{3,}\s+", stripped) and not any(p.search(line) for p in GENERAL_CODE_PATTERNS):
            best_score *= 0.45
            if best_score < 1.8:
                best_language = None
        return best_score, best_language

    @classmethod
    def classify_paragraph(cls, paragraph: str) -> tuple[bool, str]:
        lines = [line for line in paragraph.splitlines() if line.strip()]
        if not lines:
            return False, "Text"
        scores: list[float] = []
        language_scores: dict[str, float] = {}
        strong_lines = 0
        for line in lines:
            score, language = cls.line_signals(line)
            scores.append(score)
            if score >= 2.0:
                strong_lines += 1
            if language:
                language_scores[language] = language_scores.get(language, 0.0) + score
        average = sum(scores) / max(1, len(scores))
        # A single unmistakable command/statement is accepted; longer
        # paragraphs need a stronger overall code signal.
        is_code = (len(lines) == 1 and max(scores) >= 2.65) or (strong_lines >= 1 and average >= 1.45) or (strong_lines >= 2 and average >= 1.05)
        language = max(language_scores, key=language_scores.get) if language_scores else "Text"
        return is_code, language

    @classmethod
    def parse_unfenced(cls, text: str) -> list[Segment]:
        paragraphs: list[str] = []
        current: list[str] = []
        for line in text.splitlines():
            if line.strip():
                current.append(line)
            elif current:
                paragraphs.append("\n".join(current).strip("\n"))
                current = []
        if current:
            paragraphs.append("\n".join(current).strip("\n"))

        segments: list[Segment] = []
        for paragraph in paragraphs:
            is_code, language = cls.classify_paragraph(paragraph)
            kind = "code" if is_code else "text"
            if segments and segments[-1].kind == kind:
                segments[-1].text += ("\n\n" if kind == "code" else "\n\n") + paragraph
                if kind == "code" and segments[-1].language == "Text" and language != "Text":
                    segments[-1].language = language
            else:
                segments.append(Segment(kind=kind, text=paragraph, language=language if is_code else "Text"))
        return segments

    @classmethod
    def parse(cls, raw_text: str) -> list[Segment]:
        text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        lines = text.split("\n")
        segments: list[Segment] = []
        outside: list[str] = []
        i = 0
        while i < len(lines):
            match = FENCE_OPEN_RE.match(lines[i])
            if not match:
                outside.append(lines[i])
                i += 1
                continue

            # Flush normal text/code accumulated before this explicit fence.
            if outside:
                segments.extend(cls.parse_unfenced("\n".join(outside)))
                outside = []

            marker = match.group(1)
            raw_label = (match.group(2) or "").strip()
            language = cls.normalize_language(raw_label)
            i += 1
            code_lines: list[str] = []
            closing_re = re.compile(r"^\s*" + re.escape(marker[0]) + r"{" + str(len(marker)) + r",}\s*$")
            while i < len(lines) and not closing_re.match(lines[i]):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1  # Skip closing fence.
            code = "\n".join(code_lines)
            if not raw_label:
                language = cls.guess_language(code)
            segments.append(Segment("code", code, language, explicit_fence=True))

        if outside:
            segments.extend(cls.parse_unfenced("\n".join(outside)))

        # Merge adjacent same-kind segments while retaining explicit code labels.
        merged: list[Segment] = []
        for segment in segments:
            if not segment.text.strip():
                continue
            if merged and merged[-1].kind == segment.kind == "text":
                merged[-1].text += "\n\n" + segment.text
            elif merged and merged[-1].kind == segment.kind == "code" and not segment.explicit_fence and not merged[-1].explicit_fence:
                merged[-1].text += "\n\n" + segment.text
                if merged[-1].language == "Text" and segment.language != "Text":
                    merged[-1].language = segment.language
            else:
                merged.append(segment)
        return merged

    @classmethod
    def guess_language(cls, code: str) -> str:
        scores: dict[str, float] = {}
        for line in code.splitlines():
            score, language = cls.line_signals(line)
            if language:
                scores[language] = scores.get(language, 0.0) + score
        if not scores:
            return "Text"
        language, score = max(scores.items(), key=lambda item: item[1])
        return language if score >= 2.0 else "Text"




# ---------------------------------------------------------------------------
# Document builder: RAMA code_transcript schema
# ---------------------------------------------------------------------------
def _yaml(value: str) -> str:
    return json.dumps(value or "", ensure_ascii=False)


def _fence(code: str, language: str) -> tuple[str, str]:
    longest = max((len(m.group(0)) for m in re.finditer(r"`+", code)),
                  default=0)
    n = max(3, longest + 1)
    f = "`" * n
    return f"{f}{language}\n", f"\n{f}"


def _python_imports(blocks: list) -> list[str]:
    names = []
    for b in blocks:
        for m in re.finditer(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.,\s]+))",
                             b.text, re.M):
            mod = (m.group(1) or m.group(2) or "").split(",")[0].strip()
            if mod:
                names.append(mod.split(".")[0])
    return sorted(set(names))


def format_code_transcript(raw_text: str, *, title: str = "",
                           source_url: str = "", source_name: str = "",
                           retrieved: str = "", topics: Optional[list] = None,
                           fallback_language: str = "") -> tuple[str, dict]:
    """Mixed prose+code text -> RAMA code_transcript Markdown + stats."""
    segments = MixedContentParser.parse(raw_text or "")
    if fallback_language and fallback_language != "Text":
        for seg in segments:
            if seg.kind == "code" and seg.language == "Text":
                seg.language = fallback_language
    code_pos = [i for i, s in enumerate(segments) if s.kind == "code"]
    code_blocks = [segments[i] for i in code_pos]
    languages = sorted({b.language for b in code_blocks if b.language != "Text"},
                       key=str.lower)

    if not title:
        first = next((s.text.splitlines()[0] for s in segments
                      if s.kind == "text" and s.text.splitlines()), "")
        title = (first or "Code transcript").strip()[:80]

    # frontmatter
    fm = ["---",
          f"id: {_yaml('code-' + uuid.uuid4().hex[:12])}",
          f"title: {_yaml(title)}",
          f"source: {_yaml(source_name or 'Unknown')}",
          'source_type: "code_transcript"',
          f"url: {_yaml(source_url)}",
          f"retrieved: {_yaml(retrieved or str(date.today()))}",
          'type: "code_transcript"',
          "programming_languages:"]
    if languages:
        fm += [f"  - {_yaml(l.lower())}" for l in languages]
    else:
        fm[-1] = "programming_languages: []"
    fm.append("topics:")
    if topics:
        fm += [f"  - {_yaml(t)}" for t in topics]
    else:
        fm[-1] = "topics: []"
    fm.append("---")

    if not code_blocks:
        context = "\n\n".join(s.text for s in segments if s.kind == "text").strip()
        explanation = ("No code blocks were detected. Review the source text "
                       "or add explicit Markdown fences around code.")
    else:
        first_code = code_pos[0]
        context = "\n\n".join(s.text for s in segments[:first_code]
                              if s.kind == "text").strip() or \
            "Code extracted from the supplied source material."
        between = []
        prev = first_code
        for cur in code_pos[1:]:
            between.append("\n\n".join(s.text for s in segments[prev + 1:cur]
                                        if s.kind == "text").strip())
            prev = cur
        explanation = "\n\n".join(s.text for s in segments[code_pos[-1] + 1:]
                                   if s.kind == "text").strip() or \
            "No additional explanation was provided after the extracted code blocks."

    parts = fm + ["", f"# {title}", "", "## Context", "", context or "—", "",
                  "## Code", ""]
    for i, block in enumerate(code_blocks, 1):
        purpose = ("Extracted code example from the supplied material."
                   if i == 1 else
                   (between[i - 2] or "Additional code example from the supplied material."))
        lang = block.language or "Text"
        f_open, f_close = _fence(block.text, lang)
        parts += [f"### Code Block {i} — Extracted example {i}", "",
                  f"**Language:** {lang}", "",
                  f"**Purpose:** {purpose.replace(chr(10), ' ').strip()}", "",
                  f_open, block.text.rstrip("\n"), f_close, ""]
    if not code_blocks:
        parts += ["No code blocks were detected in the supplied text.", ""]

    parts += ["## Explanation", "", explanation, "", "## Requirements", "",
              "- Language version: Not specified in the source."]
    imports = _python_imports(code_blocks)
    parts.append("- Libraries: Detected imports — " +
                 ", ".join(f"`{n}`" for n in imports) +
                 " (verify which are third-party)." if imports else
                 "- Libraries: Not specified or not detected.")
    parts += ["- Dependencies: Not specified in the source.",
              "- Environment: Not specified in the source.", "",
              "## Usage", "", "```bash",
              "# Execution instructions were not explicitly provided in the source.",
              "```", "", "## Expected Output", "", "```text",
              "Not provided in the source.", "```", "",
              "## References"]
    if source_url:
        parts.append(f"- Original source: [{source_name or title}]({source_url})")
    else:
        parts.append("- Original source: Not provided.")
    parts += ["- Documentation: Not specified.",
              "- Related resources: Not specified.", "",
              "## Notes", "",
              "- Code completeness: Not independently assessed; review against the original source.",
              "- Code tested: No.",
              "- Modifications: Markdown formatting and heuristic language labels only; manually review the extracted code.",
              "- Execution environment: Not specified."]
    md = "\n".join(parts).rstrip() + "\n"
    stats = {"code_blocks": len(code_blocks), "languages": languages,
             "characters": len(md)}
    return md, stats
