"use client";

import { useEffect, useState } from "react";
import { api, Doc } from "@/lib/api";

type Q = {
  question: string;
  options: string[];
  answer_index?: number;
  explanation?: string;
  source?: { title: string; page_number: number; document_id: string };
};
type Quiz = {
  id: string; topic: string; difficulty: string; total: number; score: number | null;
  user_answers: number[] | null; completed_at: string | null; created_at: string; questions: Q[];
};

export default function QuizPage() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [history, setHistory] = useState<Quiz[]>([]);
  const [topic, setTopic] = useState("");
  const [docId, setDocId] = useState("");
  const [num, setNum] = useState(5);
  const [difficulty, setDifficulty] = useState("medium");
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [answers, setAnswers] = useState<(number | null)[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = () => api<Quiz[]>("/quizzes").then(setHistory).catch(() => {});
  useEffect(() => {
    api<Doc[]>("/documents").then((d) => setDocs(d.filter((x) => x.status === "ready"))).catch(() => {});
    loadHistory();
  }, []);

  async function generate() {
    setBusy(true); setError(null);
    try {
      const q = await api<Quiz>("/quizzes", {
        method: "POST",
        body: JSON.stringify({ topic: topic || null, document_id: docId || null, num_questions: num, difficulty }),
      });
      setQuiz(q); setAnswers(Array(q.questions.length).fill(null));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  async function submit() {
    if (!quiz) return;
    setBusy(true); setError(null);
    try {
      const q = await api<Quiz>(`/quizzes/${quiz.id}/submit`, { method: "POST", body: JSON.stringify({ answers }) });
      setQuiz(q); loadHistory();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  async function openPast(id: string) {
    const q = await api<Quiz>(`/quizzes/${id}`);
    setQuiz(q); setAnswers(q.user_answers ?? Array(q.questions.length).fill(null));
  }

  const done = !!quiz?.completed_at;

  return (
    <div className="h-full overflow-y-auto p-8">
      <h1 className="text-2xl font-bold">Practice quiz</h1>
      <p className="mt-1 text-sm text-slate-500">MCQs generated only from your notes, with the page each answer comes from.</p>

      {!quiz && (
        <div className="card mt-6 grid max-w-3xl gap-4 p-6 sm:grid-cols-2">
          <label className="text-sm sm:col-span-2">Topic
            <input className="input mt-1" placeholder="e.g. Process scheduling, SQL joins, Binary trees" value={topic} onChange={(e) => setTopic(e.target.value)} />
          </label>
          <label className="text-sm">From document (optional)
            <select className="input mt-1" value={docId} onChange={(e) => setDocId(e.target.value)}>
              <option value="">All my notes</option>
              {docs.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="text-sm">Questions
              <input className="input mt-1" type="number" min={1} max={15} value={num} onChange={(e) => setNum(+e.target.value)} />
            </label>
            <label className="text-sm">Difficulty
              <select className="input mt-1" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                <option>easy</option><option>medium</option><option>hard</option>
              </select>
            </label>
          </div>
          {error && <p className="text-sm text-rose-600 sm:col-span-2">{error}</p>}
          <button className="btn-primary sm:col-span-2" disabled={busy || (!topic && !docId)} onClick={generate}>
            {busy ? "Generating from your notes..." : "Generate quiz"}
          </button>
        </div>
      )}

      {quiz && (
        <div className="mt-6 max-w-3xl space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <div className="font-semibold">{quiz.topic}</div>
              <div className="text-xs capitalize text-slate-500">{quiz.difficulty} · {quiz.total} questions</div>
            </div>
            {done && (
              <div className={`rounded-full px-4 py-1 text-sm font-bold ${quiz.score! / quiz.total >= 0.6 ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
                Score: {quiz.score}/{quiz.total}
              </div>
            )}
          </div>

          {quiz.questions.map((q, i) => (
            <div key={i} className="card p-5">
              <div className="font-medium">{i + 1}. {q.question}</div>
              <div className="mt-3 space-y-2">
                {q.options.map((o, j) => {
                  const picked = answers[i] === j;
                  const correct = done && q.answer_index === j;
                  const wrong = done && picked && q.answer_index !== j;
                  return (
                    <button
                      key={j}
                      disabled={done}
                      onClick={() => setAnswers((a) => a.map((x, k) => (k === i ? j : x)))}
                      className={`w-full rounded-lg border px-3 py-2 text-left text-sm transition ${
                        correct ? "border-emerald-500 bg-emerald-50" : wrong ? "border-rose-500 bg-rose-50" : picked ? "border-brand-500 bg-brand-50" : "border-slate-200 hover:border-slate-400"
                      }`}
                    >
                      <span className="mr-2 font-semibold">{String.fromCharCode(65 + j)}.</span>{o}
                    </button>
                  );
                })}
              </div>
              {done && (
                <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
                  {q.explanation}
                  {q.source && <div className="mt-1 text-xs text-slate-400">Source: {q.source.title}, page {q.source.page_number}</div>}
                </div>
              )}
            </div>
          ))}

          {error && <p className="text-sm text-rose-600">{error}</p>}
          <div className="flex gap-2">
            {!done && <button className="btn-primary" disabled={busy || answers.some((a) => a === null)} onClick={submit}>Submit answers</button>}
            <button className="btn-ghost" onClick={() => setQuiz(null)}>{done ? "New quiz" : "Cancel"}</button>
          </div>
        </div>
      )}

      {!quiz && history.length > 0 && (
        <div className="mt-10 max-w-3xl">
          <h2 className="mb-3 font-semibold">Past quizzes</h2>
          <div className="card divide-y divide-slate-100">
            {history.map((h) => (
              <button key={h.id} onClick={() => openPast(h.id)} className="flex w-full items-center justify-between px-4 py-3 text-left text-sm hover:bg-slate-50">
                <span>{h.topic} <span className="text-xs capitalize text-slate-400">· {h.difficulty}</span></span>
                <span className="text-slate-500">{h.completed_at ? `${h.score}/${h.total}` : "Not submitted"} · {new Date(h.created_at).toLocaleDateString()}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
