"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Memory = { id: number; content: string; kind: string; created_at: string };
const KIND_STYLE: Record<string, string> = {
  goal: "bg-brand-50 text-brand-700",
  weakness: "bg-rose-50 text-rose-700",
  preference: "bg-violet-50 text-violet-700",
  fact: "bg-slate-100 text-slate-600",
};

export default function MemoryPage() {
  const [items, setItems] = useState<Memory[]>([]);
  const [content, setContent] = useState("");
  const [kind, setKind] = useState("goal");
  const [error, setError] = useState<string | null>(null);

  const load = () => api<Memory[]>("/memories").then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api("/memories", { method: "POST", body: JSON.stringify({ content, kind }) });
      setContent("");
      load();
    } catch (e) { setError((e as Error).message); }
  }

  async function remove(id: number) {
    await api(`/memories/${id}`, { method: "DELETE" });
    setItems((x) => x.filter((m) => m.id !== id));
  }

  return (
    <div className="h-full overflow-y-auto p-8">
      <h1 className="text-2xl font-bold">What GetPlaced remembers about you</h1>
      <p className="mt-1 max-w-2xl text-sm text-slate-500">
        Memories personalise answers across sessions (target companies, preferred language, weak areas). They are learned
        automatically from chats and quizzes; you can add or delete them anytime. They are never used as a source of facts.
      </p>

      <form onSubmit={add} className="card mt-6 flex max-w-3xl gap-2 p-4">
        <select className="input w-36" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="goal">Goal</option><option value="weakness">Weakness</option>
          <option value="preference">Preference</option><option value="fact">Fact</option>
        </select>
        <input className="input" placeholder='e.g. "I am targeting Google and Microsoft SDE roles in 2027"' value={content} onChange={(e) => setContent(e.target.value)} minLength={3} required />
        <button className="btn-primary">Add</button>
      </form>
      {error && <p className="mt-2 text-sm text-rose-600">{error}</p>}

      <div className="mt-6 max-w-3xl space-y-2">
        {items.map((m) => (
          <div key={m.id} className="card flex items-center gap-3 px-4 py-3">
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${KIND_STYLE[m.kind] ?? KIND_STYLE.fact}`}>{m.kind}</span>
            <span className="flex-1 text-sm">{m.content}</span>
            <span className="text-xs text-slate-400">{new Date(m.created_at).toLocaleDateString()}</span>
            <button className="text-slate-400 hover:text-rose-600" onClick={() => remove(m.id)} title="Forget">✕</button>
          </div>
        ))}
        {items.length === 0 && <p className="text-sm text-slate-400">Nothing remembered yet. Tell the chatbot about your goals, e.g. &quot;Remember that I prefer Java&quot;.</p>}
      </div>
    </div>
  );
}
