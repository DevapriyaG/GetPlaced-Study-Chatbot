"use client";

import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";

type Topic = { topic: string; questions: number; quizzes: number; avg_score: number | null };
type Progress = {
  documents: number; questions_asked: number; quizzes_completed: number; avg_quiz_score: number | null; streak_days: number;
  activity: { date: string; count: number }[];
  quiz_history: { date: string; topic: string; percent: number }[];
  topics: Topic[]; weak_topics: Topic[]; strong_topics: Topic[];
};

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="card p-5">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 text-3xl font-bold text-slate-800">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export default function ProgressPage() {
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Progress>("/progress").then(setP).catch((e) => setError(e.message)); }, []);

  if (error) return <p className="p-8 text-rose-600">{error}</p>;
  if (!p) return <p className="p-8 text-slate-400">Loading...</p>;

  return (
    <div className="h-full space-y-6 overflow-y-auto p-8">
      <h1 className="text-2xl font-bold">Your progress</h1>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat label="Streak" value={`${p.streak_days}🔥`} hint="consecutive study days" />
        <Stat label="Doubts asked" value={p.questions_asked} />
        <Stat label="Quizzes" value={p.quizzes_completed} />
        <Stat label="Avg quiz score" value={p.avg_quiz_score != null ? `${p.avg_quiz_score}%` : "-"} />
        <Stat label="Documents" value={p.documents} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="card p-5">
          <h2 className="mb-4 font-semibold">Study activity (last 30 days)</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={p.activity}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
              <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} fontSize={11} interval={4} />
              <YAxis allowDecimals={false} fontSize={11} width={28} />
              <Tooltip />
              <Bar dataKey="count" name="Activities" fill="#2f6fed" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="card p-5">
          <h2 className="mb-4 font-semibold">Quiz scores over time</h2>
          {p.quiz_history.length === 0 ? (
            <p className="text-sm text-slate-400">Take a quiz to see your trend.</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={p.quiz_history.map((q, i) => ({ ...q, n: i + 1 }))}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="n" fontSize={11} />
                <YAxis domain={[0, 100]} fontSize={11} width={32} unit="%" />
                <Tooltip formatter={(v) => `${v}%`} labelFormatter={(_l, pl) => pl?.[0]?.payload?.topic ?? ""} />
                <Line type="monotone" dataKey="percent" name="Score" stroke="#2f6fed" strokeWidth={2} dot />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="card p-5">
          <h2 className="mb-3 font-semibold text-rose-700">Weak topics - revise these</h2>
          {p.weak_topics.length === 0 ? <p className="text-sm text-slate-400">None yet 🎉 (based on quiz scores below 60%)</p> :
            p.weak_topics.map((t) => <div key={t.topic} className="flex justify-between py-1 text-sm"><span>{t.topic}</span><span className="font-semibold text-rose-600">{t.avg_score}%</span></div>)}
        </div>
        <div className="card p-5">
          <h2 className="mb-3 font-semibold text-emerald-700">Strong topics</h2>
          {p.strong_topics.length === 0 ? <p className="text-sm text-slate-400">Score 80%+ on a quiz to see topics here.</p> :
            p.strong_topics.map((t) => <div key={t.topic} className="flex justify-between py-1 text-sm"><span>{t.topic}</span><span className="font-semibold text-emerald-600">{t.avg_score}%</span></div>)}
        </div>
      </div>

      <div className="card p-5">
        <h2 className="mb-3 font-semibold">Topics you&apos;ve studied</h2>
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase text-slate-400">
            <tr><th className="py-2">Topic</th><th>Doubts</th><th>Quizzes</th><th>Avg score</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {p.topics.map((t) => (
              <tr key={t.topic}><td className="py-2">{t.topic}</td><td>{t.questions}</td><td>{t.quizzes}</td><td>{t.avg_score != null ? `${t.avg_score}%` : "-"}</td></tr>
            ))}
          </tbody>
        </table>
        {p.topics.length === 0 && <p className="text-sm text-slate-400">Ask some doubts to start tracking topics.</p>}
      </div>
    </div>
  );
}
