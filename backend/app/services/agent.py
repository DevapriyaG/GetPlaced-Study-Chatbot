"""The Augmented-LLM agent: Gemini + tools (notes search, web search, progress, memory) + guardrails.

Loop:
  1. recall long-term memories relevant to the question -> injected into the system prompt
  2. step 0 forces a tool call (mode=ANY) so retrieval ALWAYS happens before answering
  3. model calls tools until it writes a final answer (max MAX_STEPS)
  4. guard.apply_guard validates citations + verifies claims, or refuses
"""
import json
import logging
from dataclasses import dataclass, field

from google.genai import types

from .. import llm
from ..config import get_settings
from ..db import get_db
from . import guard, memory, retrieval
from .progress import compute_progress
from .web_search import web_search

log = logging.getLogger(__name__)
MAX_STEPS = 5

SYSTEM_PROMPT = """You are GetPlaced, a placement-preparation study assistant for Computer Science
Engineering students (DSA, OS, DBMS, CN, OOP, System Design, aptitude, HR and the latest tech skills).

STRICT GROUNDING RULES - follow them exactly:
1. For any technical or study question, call `search_notes` first (rephrase / split the query and
   search again if results are weak). Answer ONLY from the passages the tools return.
2. Cite every factual sentence with the source id in square brackets, e.g. "A deadlock needs four
   conditions [S2]." Use ONLY ids that tools returned to you. Never invent ids, pages or facts.
3. If the notes don't contain the answer and web search is unavailable or also empty, reply with
   exactly: NOT_IN_NOTES
4. Web results ([W#]) are allowed only if `web_search` is available. Say clearly when part of the
   answer comes from the web rather than the student's notes.
5. For greetings, thanks, or questions about the student's own progress/memories/documents (no
   study content), start your reply with [CHAT] and keep it short, without citations.
6. Style: clear, exam/interview oriented. Use short paragraphs, bullet points, code blocks
   (prefer the student's preferred language if known), and finish technical answers with a
   one-line "Interview tip" when useful - still citing sources for any facts in it.
"""


def _decl(name: str, desc: str, props: dict | None = None, required: list[str] | None = None) -> types.FunctionDeclaration:
    params = {"type": "object", "properties": props or {}}
    if required:
        params["required"] = required
    return types.FunctionDeclaration(name=name, description=desc, parameters=params)


TOOLS_BASE = [
    _decl(
        "search_notes",
        "Semantic + keyword search over the student's uploaded study PDFs. Returns passages with ids "
        "(S1, S2...), document title and exact page number.",
        {"query": {"type": "string", "description": "A focused search query"}},
        ["query"],
    ),
    _decl("list_my_documents", "List the study PDFs the student has uploaded."),
    _decl("get_my_progress", "Get the student's study stats: streak, quiz scores, weak and strong topics."),
    _decl(
        "save_memory",
        "Save a durable fact about the student (goal, target company, weakness, preference) when they ask you to remember something.",
        {
            "content": {"type": "string"},
            "kind": {"type": "string", "enum": ["goal", "weakness", "preference", "fact"]},
        },
        ["content", "kind"],
    ),
]
TOOL_WEB = _decl(
    "web_search",
    "Search the internet for up-to-date information (new technologies, company hiring processes, "
    "recent versions). Use only when the notes don't cover the question or the student asks for latest info.",
    {"query": {"type": "string"}},
    ["query"],
)


@dataclass
class AgentResult:
    text: str
    grounded: str
    citations: list[dict]
    tool_trace: list[dict] = field(default_factory=list)


class Agent:
    def __init__(self, user_id: str, allow_web: bool, document_ids: list[str] | None):
        self.user_id = user_id
        self.allow_web = allow_web
        self.document_ids = document_ids or None
        self.registry = guard.SourceRegistry()
        self.trace: list[dict] = []

    # ---------------- tools ----------------
    def _run_tool(self, name: str, args: dict) -> dict:
        if name == "search_notes":
            passages = retrieval.search_notes(self.user_id, args.get("query", ""), self.document_ids)
            if not passages:
                return {"results": [], "note": "No sufficiently relevant passages found in the notes."}
            out = []
            for p in passages:
                src = self.registry.add(
                    "notes", title=p.title, content=p.content, page_number=p.page_number, document_id=p.document_id
                )
                out.append({"id": src.id, "document": p.title, "page": p.page_number, "text": p.content})
            return {"results": out}

        if name == "web_search" and self.allow_web:
            r = web_search(args.get("query", ""))
            if not r:
                return {"results": [], "note": "No web results."}
            src = self.registry.add("web", title=r["title"], content=r["content"], url=r["url"])
            return {"results": [{"id": src.id, "summary": r["content"], "links": r["links"]}]}

        if name == "list_my_documents":
            docs = (
                get_db().table("documents").select("title,page_count,status")
                .eq("user_id", self.user_id).order("created_at", desc=True).execute().data
            )
            return {"documents": docs}

        if name == "get_my_progress":
            p = compute_progress(self.user_id)
            return {k: p[k] for k in ("questions_asked", "quizzes_completed", "avg_quiz_score", "streak_days", "weak_topics", "strong_topics")}

        if name == "save_memory":
            saved = memory.add_memory(self.user_id, args["content"], args.get("kind", "fact"))
            return {"saved": bool(saved), "note": None if saved else "Already remembered."}

        return {"error": f"Unknown or disabled tool {name}"}

    # ---------------- loop ----------------
    def run(self, question: str, history: list[dict]) -> AgentResult:
        s = get_settings()
        memories = memory.recall(self.user_id, question)
        system = SYSTEM_PROMPT
        if memories:
            system += "\nWhat you remember about this student (use to personalise, never as a fact source):\n" + "\n".join(
                f"- ({m['kind']}) {m['content']}" for m in memories
            )
        if not self.allow_web:
            system += "\nWeb search is DISABLED for this message."

        tools = [types.Tool(function_declarations=TOOLS_BASE + ([TOOL_WEB] if self.allow_web else []))]
        contents: list[types.Content] = [
            types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["content"])])
            for m in history
        ]
        contents.append(types.Content(role="user", parts=[types.Part(text=question)]))

        final_text = ""
        for step in range(MAX_STEPS):
            cfg = types.GenerateContentConfig(
                system_instruction=system,
                tools=tools,
                temperature=0.2,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                tool_config=types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode="ANY" if step == 0 else "AUTO")
                ),
            )
            res = llm.generate(contents, cfg)
            calls = res.function_calls or []
            if not calls:
                final_text = res.text or ""
                break

            contents.append(res.candidates[0].content)
            parts = []
            for call in calls:
                args = dict(call.args or {})
                try:
                    result = self._run_tool(call.name, args)
                except Exception as e:  # noqa: BLE001
                    log.exception("tool %s failed", call.name)
                    result = {"error": str(e)[:300]}
                self.trace.append({"tool": call.name, "args": args, "n_results": len(result.get("results", []) or [])})
                parts.append(types.Part.from_function_response(name=call.name, response={"result": json.loads(json.dumps(result, default=str))}))
            contents.append(types.Content(role="user", parts=parts))
        else:
            # ran out of steps: ask for a final answer without tools
            res = llm.generate(contents, types.GenerateContentConfig(system_instruction=system, temperature=0.2))
            final_text = res.text or ""

        g = guard.apply_guard(final_text, self.registry, s.strict_verify)
        if g.unsupported:
            self.trace.append({"tool": "verifier", "blocked_claims": g.unsupported})
        return AgentResult(g.text, g.grounded, g.citations, self.trace)
