"""Offline unit tests for chunking and the hallucination guard (no API keys needed)."""
import pymupdf as fitz

from app.services import guard
from app.services.pdf_ingest import chunk_page, chunk_pdf


def _pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=9)
    return doc.tobytes()


def test_chunks_never_cross_pages_and_keep_page_numbers():
    p1 = "Deadlock requires mutual exclusion, hold and wait, no preemption and circular wait. " * 30
    p2 = "Normalization removes redundancy. 3NF removes transitive dependencies. " * 30
    pages, chunks = chunk_pdf(_pdf([p1, p2]), size=500, overlap=80)
    assert pages == 2
    assert {c.page_number for c in chunks} == {1, 2}
    assert all(("Deadlock" in c.content) != ("Normalization" in c.content) for c in chunks)
    assert all(len(c.content) <= 500 + 80 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_blank_page_produces_no_chunks():
    assert chunk_page("  12  ", 3, 500, 50) == []


def _registry() -> guard.SourceRegistry:
    r = guard.SourceRegistry()
    r.add("notes", title="OS Notes", content="A deadlock needs four Coffman conditions.", page_number=12, document_id="d1")
    return r


def test_valid_citation_passes():
    g = guard.apply_guard("Deadlock needs four conditions [S1].", _registry(), strict_verify=False)
    assert g.grounded == "notes"
    assert g.citations[0]["page_number"] == 12


def test_fabricated_citation_is_refused():
    g = guard.apply_guard("Paging uses TLBs [S7].", _registry(), strict_verify=False)
    assert g.grounded == "refused"
    assert g.text == guard.REFUSAL


def test_uncited_answer_is_refused():
    assert guard.apply_guard("Deadlock is bad.", _registry(), strict_verify=False).grounded == "refused"


def test_not_in_notes_marker():
    assert guard.apply_guard("NOT_IN_NOTES", _registry(), strict_verify=False).grounded == "refused"


def test_mixed_valid_and_fake_citations_strips_fake():
    g = guard.apply_guard("Four conditions [S1, S9].", _registry(), strict_verify=False)
    assert "[S1]" in g.text and "S9" not in g.text


def test_chat_escape_hatch_is_capped():
    assert guard.apply_guard("[CHAT] Hi! Ready to study?", _registry(), False).grounded == "chat"
    assert guard.apply_guard("[CHAT] " + "x" * 2000, _registry(), False).grounded == "refused"
    assert guard.apply_guard("[CHAT] Deadlock is [S1]", _registry(), False).grounded == "refused"


def test_verifier_blocks_unsupported(monkeypatch):
    monkeypatch.setattr(guard, "verify", lambda a, s: (False, ["made-up claim"]))
    g = guard.apply_guard("Deadlock needs 7 conditions [S1].", _registry(), strict_verify=True)
    assert g.grounded == "refused" and g.unsupported == ["made-up claim"]
