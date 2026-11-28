# GetPlaced 🎓 - Placement Study Assistant

An **Augmented-LLM AI agent** that clears CSE students' doubts **only from their own study PDFs**,
cites the **exact page**, and refuses to answer when the notes don't cover it.
It also generates practice quizzes, tracks progress over time, and remembers each student's goals.

| Layer | Tech |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, Tailwind v4, Recharts |
| Backend | FastAPI (Python 3.12) |
| LLM + embeddings | Google Gemini (`gemini-2.5-flash`, `gemini-embedding-001` @ 768 dims) |
| Database / auth / files | Supabase: Postgres + pgvector, Supabase Auth, Supabase Storage |

---

## Architecture

```
 Next.js UI ──(Supabase JWT)──▶ FastAPI ──▶ Agent loop (Gemini function calling)
     │                              │            ├─ search_notes  → hybrid RAG (pgvector + full-text, RRF)
     │ login (Supabase Auth)        │            ├─ web_search    → Gemini Google-Search grounding (opt-in)
     ▼                              │            ├─ get_my_progress / list_my_documents
 Supabase ◀─────────────────────────┘            └─ save_memory   → long-term memory
  ├ Postgres: documents, chunks(vector), chat_sessions, messages, memories, quizzes, study_events
  └ Storage: original PDFs (opened at the cited page via signed URL)
```

### The Augmented LLM pattern
* **Retrieval / search**: hybrid semantic + keyword search with Reciprocal Rank Fusion (`match_chunks` SQL function), plus optional web search.
* **Tools**: Gemini function calling with a manual loop (max 5 steps). Step 0 *forces* a tool call, so retrieval always happens before answering.
* **Memory**:
  * *Short-term*: the last 10 messages of the session.
  * *Long-term*: facts about the student, stored as vectors and recalled by similarity. After each turn a "reflection" call extracts durable facts and tags the topic for progress tracking. Low quiz scores are stored as weaknesses.

### Large files and page-exact citations
* PDFs are parsed page by page with PyMuPDF. **Chunks never cross a page boundary**, so every citation is one exact page.
* A recursive splitter (paragraph → line → sentence → word) produces ~1200-character chunks with 200-character overlap.
* Embedding and insertion run in batches of 50 in a background task. `pages_processed` drives the progress bar in the UI.
* Gemini rate limits (429/503) are retried with exponential backoff.
* Scanned PDFs with no text layer are detected and reported (they need OCR first).

### Hallucination blocking (4 layers, see `backend/app/services/guard.py`)
1. **Relevance floor**: passages with cosine similarity below `MIN_RELEVANCE` are never shown to the model.
2. **Prompt contract**: every claim must carry an `[S#]`/`[W#]` id, or the model must reply `NOT_IN_NOTES`.
3. **Citation validation**: fake ids are stripped, and an answer left with zero valid citations is replaced by a refusal.
4. **Independent verifier** (`STRICT_VERIFY=true`): a second LLM pass checks the answer against the cited passages. Unsupported claims block the answer, and the blocked claims appear under "Agent steps".

Small talk ("hi", "what are my weak topics?") uses a length-capped `[CHAT]` path that can't carry citations.

---

## Setup (about 15 minutes)

### 1. Supabase
1. Create a free project at https://supabase.com.
2. **SQL Editor → New query** → paste [`supabase/schema.sql`](supabase/schema.sql) → **Run**.
   This creates the tables, pgvector indexes, row-level security policies, the search functions and the private `documents` storage bucket.
3. *(Optional, for faster local testing)* **Authentication → Providers → Email**: turn off "Confirm email".
4. Copy from **Project Settings → API**: the Project URL, the `anon` public key and the `service_role` secret key.

### 2. Gemini key
Get a free key at https://aistudio.google.com/apikey.

### 3. Backend
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
# edit .env: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, GEMINI_API_KEY
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs · Tests (offline, no keys needed): `pytest -q`

### 4. Frontend
```powershell
cd frontend
npm install
# edit .env.local: NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
npm run dev
```
Open http://localhost:3000 → create an account → upload a PDF → ask doubts.

> ⚠️ Never put the `service_role` key in the frontend. It belongs only in `backend/.env`.

---

## Tuning

| Variable | Default | Effect |
|---|---|---|
| `MIN_RELEVANCE` | 0.55 | Raise it for stricter refusals, lower it if relevant notes are being missed |
| `TOP_K` | 8 | Passages per search |
| `STRICT_VERIFY` | true | Second fact-check pass (more accurate, roughly 1 extra LLM call per answer) |
| `GEMINI_MODEL` | gemini-2.5-flash | Any Gemini chat model ID |
| `MAX_UPLOAD_MB` | 50 | Supabase free tier allows 50 MB per file |

## API overview
`POST /documents` (upload) · `GET /documents` · `GET /documents/{id}/url?page=N` · `DELETE /documents/{id}`
`GET|POST /sessions` · `GET|POST /sessions/{id}/messages` · `DELETE /sessions/{id}`
`POST /quizzes` · `GET /quizzes` · `GET /quizzes/{id}` · `POST /quizzes/{id}/submit`
`GET /progress` · `GET|POST /memories` · `DELETE /memories/{id}`

## Ideas for next steps
* Stream answers token by token (SSE).
* OCR scanned PDFs (Gemini vision or Tesseract).
* Spaced-repetition review of weak topics.
* Move ingestion to a job queue (Celery/RQ) for very large libraries.
* Deploy: frontend on Vercel, backend on Render or Railway.
