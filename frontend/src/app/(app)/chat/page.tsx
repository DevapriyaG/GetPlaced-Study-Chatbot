"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ChatMessage } from "@/components/ChatMessage";
import { api, Doc, Message, Session } from "@/lib/api";

const STARTERS = [
  "Explain the four conditions for deadlock with an example",
  "What is the difference between 2NF and 3NF?",
  "Give me a quick revision of TCP vs UDP",
  "What should I focus on for my weak topics?",
];

export default function ChatPage() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [docFilter, setDocFilter] = useState<string>("");
  const [input, setInput] = useState("");
  const [allowWeb, setAllowWeb] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  const loadSessions = useCallback(async () => setSessions(await api<Session[]>("/sessions")), []);

  useEffect(() => {
    loadSessions().catch((e) => setError(e.message));
    api<Doc[]>("/documents").then((d) => setDocs(d.filter((x) => x.status === "ready"))).catch(() => {});
  }, [loadSessions]);

  useEffect(() => {
    if (!active) return setMessages([]);
    api<Message[]>(`/sessions/${active}/messages`).then(setMessages).catch((e) => setError(e.message));
  }, [active]);

  useEffect(() => bottom.current?.scrollIntoView({ behavior: "smooth" }), [messages, busy]);

  async function send(text: string) {
    if (!text.trim() || busy) return;
    setError(null);
    setBusy(true);
    let sid = active;
    try {
      if (!sid) {
        const s = await api<Session>("/sessions", { method: "POST", body: JSON.stringify({}) });
        sid = s.id;
        setActive(s.id);
      }
      const optimistic: Message = {
        id: -Date.now(), role: "user", content: text, citations: [], grounded: null, tool_trace: [], created_at: new Date().toISOString(),
      };
      setMessages((m) => [...m, optimistic]);
      setInput("");
      const res = await api<{ user: Message; assistant: Message }>(`/sessions/${sid}/messages`, {
        method: "POST",
        body: JSON.stringify({ content: text, allow_web: allowWeb, document_ids: docFilter ? [docFilter] : null }),
      });
      setMessages((m) => [...m.filter((x) => x.id !== optimistic.id), res.user, res.assistant]);
      loadSessions();
    } catch (e) {
      setError((e as Error).message);
      setMessages((m) => m.filter((x) => x.id > 0));
      setInput(text);
    } finally {
      setBusy(false);
    }
  }

  async function removeSession(id: string) {
    if (!confirm("Delete this study session?")) return;
    await api(`/sessions/${id}`, { method: "DELETE" });
    if (active === id) setActive(null);
    loadSessions();
  }

  return (
    <div className="flex h-full">
      {/* sessions */}
      <div className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-slate-50">
        <div className="p-3">
          <button className="btn-primary w-full" onClick={() => setActive(null)}>+ New session</button>
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
          {sessions.map((s) => (
            <div
              key={s.id}
              onClick={() => setActive(s.id)}
              className={`group flex cursor-pointer items-center justify-between rounded-lg px-3 py-2 text-sm ${
                active === s.id ? "bg-white font-medium shadow-sm" : "text-slate-600 hover:bg-white"
              }`}
            >
              <span className="truncate">{s.title}</span>
              <button className="hidden text-slate-400 hover:text-rose-600 group-hover:block" onClick={(e) => { e.stopPropagation(); removeSession(s.id); }}>✕</button>
            </div>
          ))}
          {sessions.length === 0 && <p className="px-3 text-xs text-slate-400">No sessions yet.</p>}
        </div>
      </div>

      {/* conversation */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex-1 space-y-5 overflow-y-auto px-8 py-6">
          {messages.length === 0 && !busy && (
            <div className="mx-auto mt-16 max-w-xl text-center">
              <h1 className="text-2xl font-bold text-slate-800">What doubt can I clear today?</h1>
              <p className="mt-2 text-sm text-slate-500">
                Answers come only from your uploaded notes, with exact page citations. If it&apos;s not in your notes, I&apos;ll say so instead of guessing.
              </p>
              {docs.length === 0 && (
                <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
                  You haven&apos;t uploaded any study material yet. Go to <a href="/documents" className="font-semibold underline">Study materials</a> first.
                </p>
              )}
              <div className="mt-6 grid grid-cols-2 gap-2">
                {STARTERS.map((s) => (
                  <button key={s} onClick={() => send(s)} className="card p-3 text-left text-sm text-slate-600 hover:border-brand-500">{s}</button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => <ChatMessage key={m.id} msg={m} />)}
          {busy && (
            <div className="card inline-block px-4 py-3 text-sm text-slate-500">
              <span className="animate-pulse">Searching your notes and checking the answer...</span>
            </div>
          )}
          <div ref={bottom} />
        </div>

        <div className="border-t border-slate-200 bg-white px-8 py-4">
          {error && <p className="mb-2 text-sm text-rose-600">{error}</p>}
          <div className="mb-2 flex flex-wrap items-center gap-4 text-xs text-slate-600">
            <label className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={allowWeb} onChange={(e) => setAllowWeb(e.target.checked)} />
              🌐 Allow web search (for latest tech / company info)
            </label>
            <select className="rounded border border-slate-300 px-2 py-1" value={docFilter} onChange={(e) => setDocFilter(e.target.value)}>
              <option value="">Search all my notes</option>
              {docs.map((d) => <option key={d.id} value={d.id}>Only: {d.title}</option>)}
            </select>
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="flex gap-2">
            <textarea
              className="input min-h-[44px] resize-none"
              rows={1}
              placeholder="Ask a doubt, e.g. 'Explain virtual memory and paging'"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }}
            />
            <button className="btn-primary" disabled={busy || !input.trim()}>Ask</button>
          </form>
        </div>
      </div>
    </div>
  );
}
