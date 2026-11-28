"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, Doc } from "@/lib/api";

const mb = (b: number) => `${(b / 1024 / 1024).toFixed(1)} MB`;

export default function DocumentsPage() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [uploading, setUploading] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api<Doc[]>("/documents").then(setDocs).catch((e) => setError(e.message)), []);

  useEffect(() => { load(); }, [load]);

  // poll while anything is still being processed
  useEffect(() => {
    if (!docs.some((d) => d.status === "processing")) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | File[]) {
    setError(null);
    for (const f of Array.from(files)) {
      if (!f.name.toLowerCase().endsWith(".pdf")) { setError(`${f.name}: only PDFs are supported`); continue; }
      setUploading((u) => [...u, f.name]);
      try {
        const fd = new FormData();
        fd.append("file", f);
        await api("/documents", { method: "POST", body: fd });
        await load();
      } catch (e) {
        setError(`${f.name}: ${(e as Error).message}`);
      } finally {
        setUploading((u) => u.filter((n) => n !== f.name));
      }
    }
  }

  async function remove(d: Doc) {
    if (!confirm(`Delete "${d.title}" and all its indexed pages?`)) return;
    await api(`/documents/${d.id}`, { method: "DELETE" });
    load();
  }

  async function open(d: Doc) {
    const { url } = await api<{ url: string }>(`/documents/${d.id}/url?page=1`);
    window.open(url, "_blank", "noopener");
  }

  return (
    <div className="h-full overflow-y-auto p-8">
      <h1 className="text-2xl font-bold">Study materials</h1>
      <p className="mt-1 text-sm text-slate-500">Upload notes, textbooks, previous-year papers or interview guides (PDF). Large files are split into page-level chunks and indexed for search.</p>

      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
        onClick={() => fileRef.current?.click()}
        className={`mt-6 cursor-pointer rounded-xl border-2 border-dashed p-10 text-center transition ${drag ? "border-brand-500 bg-brand-50" : "border-slate-300 bg-white hover:border-brand-500"}`}
      >
        <div className="text-3xl">📄</div>
        <p className="mt-2 font-medium">Drop PDFs here or click to browse</p>
        <p className="text-xs text-slate-500">Up to 50 MB each. Scanned PDFs need OCR first.</p>
        <input ref={fileRef} type="file" accept="application/pdf" multiple hidden onChange={(e) => e.target.files && upload(e.target.files)} />
      </div>

      {uploading.length > 0 && <p className="mt-3 text-sm text-brand-600">Uploading {uploading.join(", ")}...</p>}
      {error && <p className="mt-3 text-sm text-rose-600">{error}</p>}

      <div className="mt-8 space-y-3">
        {docs.map((d) => {
          const pct = d.page_count ? Math.round((100 * d.pages_processed) / d.page_count) : 0;
          return (
            <div key={d.id} className="card flex items-center gap-4 p-4">
              <div className="text-2xl">📘</div>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{d.title}</div>
                <div className="text-xs text-slate-500">
                  {mb(d.size_bytes)} · {d.page_count || "?"} pages · {d.chunk_count} chunks · {new Date(d.created_at).toLocaleDateString()}
                </div>
                {d.status === "processing" && (
                  <div className="mt-2 h-1.5 w-full max-w-sm overflow-hidden rounded bg-slate-100">
                    <div className="h-full bg-brand-500 transition-all" style={{ width: `${Math.max(pct, 4)}%` }} />
                  </div>
                )}
                {d.status === "failed" && <div className="mt-1 text-xs text-rose-600">{d.error}</div>}
              </div>
              <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                d.status === "ready" ? "bg-emerald-50 text-emerald-700" : d.status === "failed" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700"
              }`}>
                {d.status === "processing" ? `Indexing ${pct}%` : d.status}
              </span>
              <button className="btn-ghost" onClick={() => open(d)}>Open</button>
              <button className="btn-ghost text-rose-600" onClick={() => remove(d)}>Delete</button>
            </div>
          );
        })}
        {docs.length === 0 && <p className="text-sm text-slate-400">No documents yet.</p>}
      </div>
    </div>
  );
}
