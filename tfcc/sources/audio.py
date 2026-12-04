"""Speech-to-text for media without captions (optional faster-whisper library).

`segments_to_document` is tested with fake segments. `transcribe` needs faster-whisper
and a model download, and was not run in this build.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ..model import Block, Document, content_hash


def _field(seg, name):
    return seg[name] if isinstance(seg, dict) else getattr(seg, name)


def segments_to_document(segments, *, title: str = "", source: str = "", language: str = "",
                         model_name: str = "") -> Document:
    blocks = []
    texts = []
    for i, seg in enumerate(segments):
        text = str(_field(seg, "text")).strip()
        if not text:
            continue
        start = float(_field(seg, "start"))
        end = _field(seg, "end")
        blocks.append(Block(kind="caption", text=text, start=start,
                            end=float(end) if end is not None else None, anchor=i))
        texts.append(text)
    return Document(
        title=title,
        source_name=Path(source).name if source else "",
        source_type="audio",
        retrieved=date.today().isoformat(),
        language=language,
        transcript_type=f"Generated ({model_name})" if model_name else "Generated",
        blocks=blocks,
        raw_hash=content_hash("\n".join(texts)),
        extra={"extractor": "faster-whisper", "source_path": source},
    )


def transcribe(path: str | Path, *, model_size: str = "base", language: str | None = None) -> Document:  # pragma: no cover
    from faster_whisper import WhisperModel  # type: ignore

    model = WhisperModel(model_size)
    segments, info = model.transcribe(str(path), language=language)
    return segments_to_document(segments, title=Path(path).stem, source=str(path),
                                language=info.language, model_name=f"faster-whisper {model_size}")
