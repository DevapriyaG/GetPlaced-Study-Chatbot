"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Citation, Message, openCitation } from "@/lib/api";

const BADGES: Record<string, { label: string; cls: string }> = {
  notes: { label: "✔ From your notes", cls: "bg-emerald-50 text-emerald-700" },
  mixed: { label: "✔ Notes + 🌐 web", cls: "bg-sky-50 text-sky-700" },
  web: { label: "🌐 From the web (not your notes)", cls: "bg-amber-50 text-amber-700" },
  refused: { label: "⛔ Not in notes - answer withheld", cls: "bg-rose-50 text-rose-700" },
};

/** Turn "[S1, W2]" into markdown links "[S1](#cite-S1)[W2](#cite-W2)" so we can render chips. */
function linkCitations(text: string) {
  return text.replace(/\[((?:[SW]\d+)(?:\s*,\s*[SW]\d+)*)\]/g, (_m, ids: string) =>
    ids.split(",").map((id) => `[${id.trim()}](#cite-${id.trim()})`).join(""),
  );
}

export function ChatMessage({ msg }: { msg: Message }) {
  if (msg.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[75%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-brand-500 px-4 py-2.5 text-sm text-white">{msg.content}</div>
      </div>
    );
  }

  const byId = Object.fromEntries(msg.citations.map((c) => [c.id, c])) as Record<string, Citation>;
  const badge = msg.grounded ? BADGES[msg.grounded] : undefined;

  return (
    <div className="flex">
      <div className="card max-w-[85%] px-5 py-4">
        {badge && <span className={`mb-2 inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${badge.cls}`}>{badge.label}</span>}
        <div className="prose prose-sm prose-slate max-w-none prose-pre:bg-slate-900 prose-pre:text-slate-100">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: ({ href, children }) => {
                const id = href?.startsWith("#cite-") ? href.slice(6) : null;
                const c = id ? byId[id] : null;
                if (c)
                  return (
                    <span className="cite" title={`${c.title}${c.page_number ? `, page ${c.page_number}` : ""}`} onClick={() => openCitation(c)}>
                      {c.kind === "notes" ? `p.${c.page_number}` : "web"}
                    </span>
                  );
                return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
              },
            }}
          >
            {linkCitations(msg.content)}
          </ReactMarkdown>
        </div>

        {msg.citations.length > 0 && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Sources</div>
            <ul className="space-y-1.5">
              {msg.citations.map((c) => (
                <li key={c.id}>
                  <button onClick={() => openCitation(c)} className="group w-full text-left text-xs" title={c.snippet}>
                    <span className="font-semibold text-brand-700">[{c.id}]</span>{" "}
                    <span className="text-slate-700 group-hover:underline">{c.title}</span>
                    {c.kind === "notes" ? (
                      <span className="text-slate-500"> - page {c.page_number}</span>
                    ) : (
                      <span className="text-slate-500"> - {c.url && new URL(c.url).hostname}</span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {msg.tool_trace?.length > 0 && (
          <details className="mt-3 text-xs text-slate-400">
            <summary className="cursor-pointer">Agent steps ({msg.tool_trace.length})</summary>
            <ul className="mt-1 space-y-0.5 font-mono">
              {msg.tool_trace.map((t, i) => (
                <li key={i}>
                  {t.tool}
                  {t.args?.query ? `("${String(t.args.query)}")` : "()"}
                  {t.n_results !== undefined && ` → ${t.n_results} results`}
                  {t.blocked_claims && ` → blocked: ${t.blocked_claims.join("; ")}`}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </div>
  );
}
