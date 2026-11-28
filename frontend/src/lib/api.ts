import { supabase } from "./supabase";

const BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new ApiError(res.status, msg);
  }
  return (res.status === 204 ? null : await res.json()) as T;
}

// ---------- shared types ----------
export type Citation = {
  id: string;
  kind: "notes" | "web";
  title: string;
  page_number: number | null;
  document_id: string | null;
  url: string | null;
  snippet: string;
};

export type Message = {
  id: number;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  grounded: "notes" | "web" | "mixed" | "refused" | "chat" | null;
  tool_trace: { tool: string; args?: Record<string, unknown>; n_results?: number; blocked_claims?: string[] }[];
  created_at: string;
};

export type Session = { id: string; title: string; updated_at: string };

export type Doc = {
  id: string;
  title: string;
  filename: string;
  size_bytes: number;
  page_count: number;
  pages_processed: number;
  chunk_count: number;
  status: "processing" | "ready" | "failed";
  error: string | null;
  created_at: string;
};

export async function openCitation(c: Citation) {
  if (c.kind === "web" && c.url) return window.open(c.url, "_blank", "noopener");
  if (c.document_id) {
    const { url } = await api<{ url: string }>(`/documents/${c.document_id}/url?page=${c.page_number ?? 1}`);
    window.open(url, "_blank", "noopener");
  }
}
