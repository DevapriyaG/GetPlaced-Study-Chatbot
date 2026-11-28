"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { supabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ type: "error" | "info"; text: string } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    const { data, error } =
      mode === "signin"
        ? await supabase.auth.signInWithPassword({ email, password })
        : await supabase.auth.signUp({ email, password });
    setBusy(false);
    if (error) return setMsg({ type: "error", text: error.message });
    if (data.session) return router.replace("/chat");
    setMsg({ type: "info", text: "Check your inbox to confirm your email, then sign in." });
    setMode("signin");
  }

  return (
    <main className="flex min-h-full items-center justify-center bg-gradient-to-br from-brand-50 to-slate-100 p-6">
      <div className="card w-full max-w-md p-8">
        <div className="mb-6 text-center">
          <div className="text-3xl font-bold text-brand-600">GetPlaced</div>
          <p className="mt-1 text-sm text-slate-500">Your placement prep assistant, grounded in your own notes.</p>
        </div>
        <form onSubmit={submit} className="space-y-4">
          <input className="input" type="email" placeholder="College email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <input className="input" type="password" placeholder="Password (min 6 chars)" minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} required />
          {msg && (
            <p className={`text-sm ${msg.type === "error" ? "text-red-600" : "text-emerald-700"}`}>{msg.text}</p>
          )}
          <button className="btn-primary w-full" disabled={busy}>
            {busy ? "Please wait..." : mode === "signin" ? "Sign in" : "Create account"}
          </button>
        </form>
        <p className="mt-5 text-center text-sm text-slate-500">
          {mode === "signin" ? "New here?" : "Already have an account?"}{" "}
          <button className="font-medium text-brand-600 hover:underline" onClick={() => setMode(mode === "signin" ? "signup" : "signin")}>
            {mode === "signin" ? "Create an account" : "Sign in"}
          </button>
        </p>
      </div>
    </main>
  );
}
