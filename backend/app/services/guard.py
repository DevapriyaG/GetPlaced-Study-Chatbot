"""Anti-hallucination guardrails.

Layer 1 (retrieval): passages below MIN_RELEVANCE are never shown to the model.
Layer 2 (prompt):    the model must cite [S#] / [W#] for every claim, or say it's not in the notes.
Layer 3 (citations): every cited id must exist in this turn's source registry; fake ids are removed.
                     An answer with no valid citations is refused.
Layer 4 (verifier):  an independent LLM pass checks the answer is supported by the cited passages.
"""
import re
from dataclasses import dataclass, field

from .. import llm

CITE_RE = re.compile(r"\[((?:[SW]\d+)(?:\s*,\s*[SW]\d+)*)\]")

REFUSAL = (
    "I couldn't find this in your uploaded notes, so I won't guess. "
    "Try rephrasing, upload material that covers this topic, or turn on **Web search** "
    "to look it up online (web answers are labelled separately)."
)

NO_ANSWER_MARKER = "NOT_IN_NOTES"
CHAT_MARKER = "[CHAT]"
CHAT_MAX_CHARS = 900


@dataclass
class Source:
    id: str                    # "S1" (notes) or "W1" (web)
    kind: str                  # "notes" | "web"
    title: str
    content: str
    page_number: int | None = None
    document_id: str | None = None
    url: str | None = None


@dataclass
class SourceRegistry:
    sources: dict[str, Source] = field(default_factory=dict)
    _n: dict[str, int] = field(default_factory=lambda: {"S": 0, "W": 0})

    def add(self, kind: str, **kw) -> Source:
        prefix = "S" if kind == "notes" else "W"
        # de-duplicate identical passages/urls found by repeated searches
        for s in self.sources.values():
            if s.kind == kind and s.content == kw.get("content") and s.url == kw.get("url"):
                return s
        self._n[prefix] += 1
        src = Source(id=f"{prefix}{self._n[prefix]}", kind=kind, **kw)
        self.sources[src.id] = src
        return src


def cited_ids(text: str) -> list[str]:
    ids: list[str] = []
    for m in CITE_RE.finditer(text):
        for part in m.group(1).split(","):
            pid = part.strip()
            if pid not in ids:
                ids.append(pid)
    return ids


def strip_invalid_citations(text: str, valid: set[str]) -> str:
    def repl(m: re.Match) -> str:
        keep = [p.strip() for p in m.group(1).split(",") if p.strip() in valid]
        return f"[{', '.join(keep)}]" if keep else ""

    return CITE_RE.sub(repl, text)


_VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "supported": {"type": "boolean"},
        "unsupported_claims": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["supported", "unsupported_claims"],
}

_VERIFY_SYSTEM = """You are a strict fact-checker. Decide whether the ANSWER's technical claims are
supported by the SOURCES. Paraphrasing, simple worked examples and connecting sentences are fine.
Mark supported=false only if the answer states substantive facts, definitions, numbers or
complexities that are NOT in, or contradict, the sources. List those claims."""


def verify(answer: str, sources: list[Source]) -> tuple[bool, list[str]]:
    ctx = "\n\n".join(f"[{s.id}] {s.content}" for s in sources)
    out = llm.generate_json(f"SOURCES:\n{ctx}\n\nANSWER:\n{answer}", _VERIFY_SCHEMA, system=_VERIFY_SYSTEM, temperature=0)
    return bool(out.get("supported", False)), list(out.get("unsupported_claims", []))


@dataclass
class GuardResult:
    text: str
    grounded: str              # notes | web | mixed | refused
    citations: list[dict]
    unsupported: list[str] = field(default_factory=list)


def apply_guard(answer: str, registry: SourceRegistry, strict_verify: bool) -> GuardResult:
    if NO_ANSWER_MARKER in answer or not answer.strip():
        return GuardResult(REFUSAL, "refused", [])

    # Small talk / app questions ("hi", "what are my weak topics?") need no citations,
    # but the escape hatch is length-capped and never allowed to carry citations.
    stripped = answer.strip()
    if stripped.startswith(CHAT_MARKER):
        body = stripped[len(CHAT_MARKER):].strip()
        if len(body) <= CHAT_MAX_CHARS and not cited_ids(body):
            return GuardResult(body, "chat", [])
        return GuardResult(REFUSAL, "refused", [])

    valid = set(registry.sources)
    answer = strip_invalid_citations(answer, valid)
    ids = [i for i in cited_ids(answer) if i in valid]
    if not ids:
        return GuardResult(REFUSAL, "refused", [])

    used = [registry.sources[i] for i in ids]
    unsupported: list[str] = []
    if strict_verify:
        ok, unsupported = verify(answer, used)
        if not ok:
            return GuardResult(
                REFUSAL + "\n\n_(A draft answer was blocked because it contained claims not supported by your notes.)_",
                "refused",
                [],
                unsupported,
            )

    kinds = {s.kind for s in used}
    grounded = "mixed" if len(kinds) == 2 else kinds.pop()
    citations = [
        {
            "id": s.id,
            "kind": s.kind,
            "title": s.title,
            "page_number": s.page_number,
            "document_id": s.document_id,
            "url": s.url,
            "snippet": s.content[:400],
        }
        for s in used
    ]
    return GuardResult(answer, grounded, citations, unsupported)
