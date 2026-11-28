-- =====================================================================
-- GetPlaced - Supabase schema
-- Run this once in Supabase Dashboard -> SQL Editor -> New query -> Run
-- =====================================================================

create extension if not exists vector;
create extension if not exists pg_trgm;

-- ---------------------------------------------------------------------
-- Study materials (PDFs)
-- ---------------------------------------------------------------------
create table if not exists public.documents (
    id              uuid primary key default gen_random_uuid(),
    user_id         uuid not null references auth.users(id) on delete cascade,
    title           text not null,
    filename        text not null,
    storage_path    text not null,
    size_bytes      bigint not null default 0,
    page_count      int not null default 0,
    pages_processed int not null default 0,
    chunk_count     int not null default 0,
    status          text not null default 'processing'
                    check (status in ('processing', 'ready', 'failed')),
    error           text,
    created_at      timestamptz not null default now()
);
create index if not exists documents_user_idx on public.documents(user_id, created_at desc);

-- Each chunk lives entirely inside ONE page, so every citation is an exact page number.
create table if not exists public.chunks (
    id           bigserial primary key,
    document_id  uuid not null references public.documents(id) on delete cascade,
    user_id      uuid not null references auth.users(id) on delete cascade,
    page_number  int not null,
    chunk_index  int not null,
    content      text not null,
    embedding    vector(768) not null,
    fts          tsvector generated always as (to_tsvector('english', content)) stored
);
create index if not exists chunks_doc_idx on public.chunks(document_id);
create index if not exists chunks_user_idx on public.chunks(user_id);
create index if not exists chunks_fts_idx on public.chunks using gin(fts);
create index if not exists chunks_embedding_idx on public.chunks
    using hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------------
-- Chat sessions & messages
-- ---------------------------------------------------------------------
create table if not exists public.chat_sessions (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references auth.users(id) on delete cascade,
    title       text not null default 'New study session',
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
create index if not exists sessions_user_idx on public.chat_sessions(user_id, updated_at desc);

create table if not exists public.messages (
    id          bigserial primary key,
    session_id  uuid not null references public.chat_sessions(id) on delete cascade,
    user_id     uuid not null references auth.users(id) on delete cascade,
    role        text not null check (role in ('user', 'assistant')),
    content     text not null,
    citations   jsonb not null default '[]'::jsonb,
    grounded    text,          -- 'notes' | 'web' | 'mixed' | 'chat' | 'refused' | null for user msgs
    tool_trace  jsonb not null default '[]'::jsonb,
    created_at  timestamptz not null default now()
);
create index if not exists messages_session_idx on public.messages(session_id, id);

-- ---------------------------------------------------------------------
-- Long-term memory (facts about the student, recalled across sessions)
-- ---------------------------------------------------------------------
create table if not exists public.memories (
    id          bigserial primary key,
    user_id     uuid not null references auth.users(id) on delete cascade,
    content     text not null,
    kind        text not null default 'fact',   -- goal | weakness | preference | fact
    embedding   vector(768) not null,
    created_at  timestamptz not null default now()
);
create index if not exists memories_user_idx on public.memories(user_id);

-- ---------------------------------------------------------------------
-- Quizzes & progress tracking
-- ---------------------------------------------------------------------
create table if not exists public.quizzes (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid not null references auth.users(id) on delete cascade,
    document_id   uuid references public.documents(id) on delete set null,
    topic         text not null,
    difficulty    text not null default 'medium',
    questions     jsonb not null,             -- includes answers; never sent raw to client
    user_answers  jsonb,
    score         int,
    total         int not null,
    created_at    timestamptz not null default now(),
    completed_at  timestamptz
);
create index if not exists quizzes_user_idx on public.quizzes(user_id, created_at desc);

create table if not exists public.study_events (
    id          bigserial primary key,
    user_id     uuid not null references auth.users(id) on delete cascade,
    event_type  text not null,   -- question | quiz_completed | document_uploaded
    topic       text,
    metadata    jsonb not null default '{}'::jsonb,
    created_at  timestamptz not null default now()
);
create index if not exists study_events_user_idx on public.study_events(user_id, created_at desc);

-- ---------------------------------------------------------------------
-- Row Level Security: users can only ever see their own rows.
-- (The backend uses the service-role key but also filters by user_id.)
-- ---------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['documents','chunks','chat_sessions','messages','memories','quizzes','study_events']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "own rows" on public.%I', t);
    execute format('create policy "own rows" on public.%I for all using (auth.uid() = user_id) with check (auth.uid() = user_id)', t);
  end loop;
end $$;

-- ---------------------------------------------------------------------
-- Hybrid search: vector similarity + full-text, fused with Reciprocal Rank Fusion.
-- Returns the cosine similarity too, so the backend can refuse when nothing is relevant.
-- ---------------------------------------------------------------------
create or replace function public.match_chunks(
    query_embedding vector(768),
    query_text      text,
    p_user_id       uuid,
    match_count     int default 8,
    p_document_ids  uuid[] default null
)
returns table (
    id bigint, document_id uuid, title text, page_number int,
    content text, similarity float, rrf_score float
)
language sql stable
as $$
with semantic as (
    select c.id,
           1 - (c.embedding <=> query_embedding) as similarity,
           row_number() over (order by c.embedding <=> query_embedding) as rank
    from public.chunks c
    where c.user_id = p_user_id
      and (p_document_ids is null or c.document_id = any(p_document_ids))
    order by c.embedding <=> query_embedding
    limit match_count * 4
),
keyword as (
    select c.id,
           row_number() over (order by ts_rank_cd(c.fts, q) desc) as rank
    from public.chunks c, websearch_to_tsquery('english', query_text) q
    where c.user_id = p_user_id
      and (p_document_ids is null or c.document_id = any(p_document_ids))
      and c.fts @@ q
    order by ts_rank_cd(c.fts, q) desc
    limit match_count * 4
),
fused as (
    select coalesce(s.id, k.id) as id,
           coalesce(1.0 / (60 + s.rank), 0) + coalesce(1.0 / (60 + k.rank), 0) as rrf_score
    from semantic s
    full outer join keyword k on s.id = k.id
)
select c.id, c.document_id, d.title, c.page_number, c.content,
       1 - (c.embedding <=> query_embedding) as similarity,
       f.rrf_score
from fused f
join public.chunks c on c.id = f.id
join public.documents d on d.id = c.document_id
order by f.rrf_score desc
limit match_count;
$$;

create or replace function public.match_memories(
    query_embedding vector(768),
    p_user_id       uuid,
    match_count     int default 5
)
returns table (id bigint, content text, kind text, similarity float)
language sql stable
as $$
    select m.id, m.content, m.kind, 1 - (m.embedding <=> query_embedding) as similarity
    from public.memories m
    where m.user_id = p_user_id
    order by m.embedding <=> query_embedding
    limit match_count;
$$;

-- ---------------------------------------------------------------------
-- Storage bucket for the original PDFs (private)
-- ---------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('documents', 'documents', false)
on conflict (id) do nothing;
