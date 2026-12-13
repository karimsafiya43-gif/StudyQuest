create table if not exists public.study_documents (
    id uuid primary key,
    user_id uuid not null references auth.users (id) on delete cascade,
    filename text not null,
    storage_path text not null unique,
    subject text not null default 'Unclassified',
    topic_name text not null default '',
    lesson jsonb,
    notes text not null default '',
    highlights jsonb not null default '[]'::jsonb
        check (jsonb_typeof(highlights) = 'array'),
    created_at timestamptz not null default now()
);

alter table public.study_documents
    add column if not exists subject text not null default 'Unclassified';

alter table public.study_documents
    add column if not exists topic_name text not null default '';

alter table public.study_documents
    add column if not exists notes text not null default '';

alter table public.study_documents
    add column if not exists highlights jsonb not null default '[]'::jsonb;

alter table public.study_documents enable row level security;

drop policy if exists "Users manage their own study documents"
    on public.study_documents;
create policy "Users manage their own study documents"
    on public.study_documents
    for all
    to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

grant select, insert, update, delete
    on public.study_documents
    to authenticated;

create table if not exists public.study_profiles (
    user_id uuid primary key references auth.users (id) on delete cascade,
    display_name text not null
        check (length(btrim(display_name)) between 2 and 24),
    created_at timestamptz not null default now()
);

alter table public.study_profiles enable row level security;

drop policy if exists "Users manage their own StudyQuest profile"
    on public.study_profiles;
create policy "Users manage their own StudyQuest profile"
    on public.study_profiles
    for all
    to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

revoke all on public.study_profiles from anon, authenticated;
grant select, insert, update on public.study_profiles to authenticated;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('study-library', 'study-library', false, 20971520, array['application/pdf'])
on conflict (id) do update
set public = false,
    file_size_limit = 20971520,
    allowed_mime_types = array['application/pdf'];

drop policy if exists "Users manage their own StudyQuest PDFs"
    on storage.objects;
create policy "Users manage their own StudyQuest PDFs"
    on storage.objects
    for all
    to authenticated
    using (
        bucket_id = 'study-library'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    )
    with check (
        bucket_id = 'study-library'
        and (storage.foldername(name))[1] = (select auth.uid()::text)
    );

create table if not exists public.study_competition_rooms (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references auth.users (id) on delete cascade,
    invite_code text not null unique check (length(invite_code) = 12),
    title text not null,
    subject text not null,
    topic_name text not null default '',
    status text not null default 'active'
        check (status in ('active', 'finished')),
    created_at timestamptz not null default now()
);

create table if not exists public.study_competition_members (
    competition_id uuid not null
        references public.study_competition_rooms (id) on delete cascade,
    user_id uuid not null references auth.users (id) on delete cascade,
    nickname text not null,
    score integer not null default 0 check (score >= 0),
    answered_count integer not null default 0 check (answered_count >= 0),
    joined_at timestamptz not null default now(),
    primary key (competition_id, user_id)
);

create table if not exists public.study_competition_questions (
    competition_id uuid not null
        references public.study_competition_rooms (id) on delete cascade,
    question_index integer not null check (question_index >= 0),
    topic_title text not null,
    question text not null,
    choices jsonb not null check (jsonb_typeof(choices) = 'array'),
    primary key (competition_id, question_index)
);

create table if not exists public.study_competition_answer_keys (
    competition_id uuid not null,
    question_index integer not null,
    answer_index integer not null check (answer_index between 0 and 3),
    explanation text not null,
    primary key (competition_id, question_index),
    foreign key (competition_id, question_index)
        references public.study_competition_questions
            (competition_id, question_index) on delete cascade
);

create table if not exists public.study_competition_answers (
    competition_id uuid not null,
    user_id uuid not null,
    question_index integer not null,
    selected_index integer not null check (selected_index between 0 and 3),
    correct boolean not null,
    answered_at timestamptz not null default now(),
    primary key (competition_id, user_id, question_index),
    foreign key (competition_id, user_id)
        references public.study_competition_members (competition_id, user_id)
        on delete cascade,
    foreign key (competition_id, question_index)
        references public.study_competition_questions
            (competition_id, question_index) on delete cascade
);

create index if not exists study_competition_members_user_recent_idx
    on public.study_competition_members (user_id, joined_at desc);

alter table public.study_competition_rooms enable row level security;
alter table public.study_competition_members enable row level security;
alter table public.study_competition_questions enable row level security;
alter table public.study_competition_answer_keys enable row level security;
alter table public.study_competition_answers enable row level security;

create or replace function public.is_study_competition_member(p_competition_id uuid)
returns boolean
language sql
security definer
set search_path = public, auth
as $$
    select exists (
        select 1
        from public.study_competition_members m
        where m.competition_id = p_competition_id
          and m.user_id = auth.uid()
    );
$$;

revoke all on function public.is_study_competition_member(uuid) from public, anon;
grant execute on function public.is_study_competition_member(uuid) to authenticated;

drop policy if exists "Competition members read their rooms"
    on public.study_competition_rooms;
create policy "Competition members read their rooms"
    on public.study_competition_rooms
    for select to authenticated
    using (public.is_study_competition_member(id));

drop policy if exists "Competition members read member list"
    on public.study_competition_members;
create policy "Competition members read member list"
    on public.study_competition_members
    for select to authenticated
    using (public.is_study_competition_member(competition_id));

drop policy if exists "Competition members read questions"
    on public.study_competition_questions;
create policy "Competition members read questions"
    on public.study_competition_questions
    for select to authenticated
    using (public.is_study_competition_member(competition_id));

drop policy if exists "Users read their own competition answers"
    on public.study_competition_answers;
create policy "Users read their own competition answers"
    on public.study_competition_answers
    for select to authenticated
    using (
        user_id = auth.uid()
        and public.is_study_competition_member(competition_id)
    );

revoke all on public.study_competition_rooms,
    public.study_competition_members,
    public.study_competition_questions,
    public.study_competition_answer_keys,
    public.study_competition_answers
    from anon, authenticated;
grant select on public.study_competition_rooms,
    public.study_competition_members,
    public.study_competition_questions,
    public.study_competition_answers
    to authenticated;

create or replace function public.create_study_competition(
    p_title text,
    p_subject text,
    p_topic_name text,
    p_nickname text,
    p_questions jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth
as $$
declare
    v_competition_id uuid := gen_random_uuid();
    v_invite_code text := upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12));
    v_question jsonb;
    v_question_index integer;
    v_question_text text;
    v_topic_title text;
    v_explanation text;
    v_answer_index integer;
begin
    if auth.uid() is null then
        raise exception 'Sign in to create a competition.';
    end if;
    if p_title is null or length(btrim(p_title)) not between 1 and 100 then
        raise exception 'Competition names must be 1 to 100 characters.';
    end if;
    if p_subject is null or length(btrim(p_subject)) not between 1 and 100 then
        raise exception 'Enter a valid subject name.';
    end if;
    if p_topic_name is not null and length(p_topic_name) > 200 then
        raise exception 'Topic names must be 200 characters or fewer.';
    end if;
    if p_nickname is null or length(btrim(p_nickname)) not between 2 and 24 then
        raise exception 'Nicknames must be 2 to 24 characters.';
    end if;
    if p_questions is null or jsonb_typeof(p_questions) <> 'array' then
        raise exception 'The competition needs a list of questions.';
    end if;
    if jsonb_array_length(p_questions) not between 1 and 10 then
        raise exception 'Competitions need between 1 and 10 questions.';
    end if;

    insert into public.study_competition_rooms (
        id, owner_id, invite_code, title, subject, topic_name
    )
    values (
        v_competition_id,
        auth.uid(),
        v_invite_code,
        btrim(p_title),
        btrim(p_subject),
        coalesce(btrim(p_topic_name), '')
    );
    insert into public.study_competition_members (
        competition_id, user_id, nickname
    )
    values (v_competition_id, auth.uid(), btrim(p_nickname));

    for v_question, v_question_index in
        select value, (ordinality - 1)::integer
        from jsonb_array_elements(p_questions) with ordinality
    loop
        if jsonb_typeof(v_question) is distinct from 'object' then
            raise exception 'A competition question is invalid.';
        end if;
        if jsonb_typeof(v_question->'choices') is distinct from 'array' then
            raise exception 'Each competition question needs four choices.';
        end if;
        if jsonb_array_length(v_question->'choices') <> 4 then
            raise exception 'Each competition question needs four choices.';
        end if;
        if coalesce(v_question->>'answer_index', '') !~ '^[0-3]$' then
            raise exception 'A competition question is invalid.';
        end if;
        v_question_text := btrim(coalesce(v_question->>'question', ''));
        v_topic_title := btrim(coalesce(v_question->>'topic_title', ''));
        v_explanation := btrim(coalesce(v_question->>'explanation', ''));
        v_answer_index := (v_question->>'answer_index')::integer;
        if v_question_text = '' or v_topic_title = '' or v_explanation = '' then
            raise exception 'Competition questions need text, a topic, and an explanation.';
        end if;

        insert into public.study_competition_questions (
            competition_id, question_index, topic_title, question, choices
        )
        values (
            v_competition_id,
            v_question_index,
            v_topic_title,
            v_question_text,
            v_question->'choices'
        );
        insert into public.study_competition_answer_keys (
            competition_id, question_index, answer_index, explanation
        )
        values (
            v_competition_id,
            v_question_index,
            v_answer_index,
            v_explanation
        );
    end loop;

    return jsonb_build_object(
        'id', v_competition_id,
        'invite_code', v_invite_code
    );
end;
$$;

create or replace function public.join_study_competition(
    p_invite_code text,
    p_nickname text
)
returns uuid
language plpgsql
security definer
set search_path = public, auth
as $$
declare
    v_competition_id uuid;
begin
    if auth.uid() is null then
        raise exception 'Sign in to join a competition.';
    end if;
    if p_nickname is null or length(btrim(p_nickname)) not between 2 and 24 then
        raise exception 'Nicknames must be 2 to 24 characters.';
    end if;
    if p_invite_code is null or upper(btrim(p_invite_code)) !~ '^[A-F0-9]{12}$' then
        raise exception 'Enter a valid 12-character invite code.';
    end if;
    select id into v_competition_id
    from public.study_competition_rooms
    where invite_code = upper(btrim(p_invite_code))
      and status = 'active';
    if v_competition_id is null then
        raise exception 'That invite code was not found or the competition has ended.';
    end if;

    insert into public.study_competition_members (
        competition_id, user_id, nickname
    )
    values (v_competition_id, auth.uid(), btrim(p_nickname))
    on conflict (competition_id, user_id)
    do update set nickname = excluded.nickname;

    return v_competition_id;
end;
$$;

create or replace function public.submit_study_competition_answer(
    p_competition_id uuid,
    p_question_index integer,
    p_selected_index integer
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth
as $$
declare
    v_answer_index integer;
    v_explanation text;
    v_correct boolean;
    v_score integer;
    v_answered_count integer;
    v_total_questions integer;
begin
    if auth.uid() is null then
        raise exception 'Sign in to submit a competition answer.';
    end if;
    if p_question_index < 0 or p_selected_index not between 0 and 3 then
        raise exception 'The selected answer is invalid.';
    end if;
    select score, answered_count
    into v_score, v_answered_count
    from public.study_competition_members
    where competition_id = p_competition_id
      and user_id = auth.uid()
    for update;
    if not found then
        raise exception 'Join this competition before answering.';
    end if;
    if exists (
        select 1
        from public.study_competition_answers
        where competition_id = p_competition_id
          and user_id = auth.uid()
          and question_index = p_question_index
    ) then
        raise exception 'You have already answered this question.';
    end if;

    select answer_index, explanation
    into v_answer_index, v_explanation
    from public.study_competition_answer_keys
    where competition_id = p_competition_id
      and question_index = p_question_index;
    if not found then
        raise exception 'That competition question was not found.';
    end if;

    v_correct := p_selected_index = v_answer_index;
    insert into public.study_competition_answers (
        competition_id, user_id, question_index, selected_index, correct
    )
    values (
        p_competition_id, auth.uid(), p_question_index, p_selected_index, v_correct
    );

    update public.study_competition_members
    set score = score + case when v_correct then 10 else 0 end,
        answered_count = answered_count + 1
    where competition_id = p_competition_id
      and user_id = auth.uid()
    returning score, answered_count into v_score, v_answered_count;

    select count(*) into v_total_questions
    from public.study_competition_questions
    where competition_id = p_competition_id;

    return jsonb_build_object(
        'correct', v_correct,
        'answer_index', v_answer_index,
        'explanation', v_explanation,
        'score', v_score,
        'answered_count', v_answered_count,
        'total_questions', v_total_questions
    );
end;
$$;

revoke all on function public.create_study_competition(text, text, text, text, jsonb)
    from public, anon;
revoke all on function public.join_study_competition(text, text)
    from public, anon;
revoke all on function public.submit_study_competition_answer(uuid, integer, integer)
    from public, anon;
grant execute on function public.create_study_competition(text, text, text, text, jsonb)
    to authenticated;
grant execute on function public.join_study_competition(text, text)
    to authenticated;
grant execute on function public.submit_study_competition_answer(uuid, integer, integer)
    to authenticated;

create or replace function public.list_study_global_leaderboard(p_limit integer default 100)
returns table (
    rank bigint,
    display_name text,
    total_xp bigint,
    is_you boolean
)
language plpgsql
security definer
set search_path = pg_catalog, public, auth, pg_temp
as $$
declare
    v_limit integer := least(greatest(coalesce(p_limit, 100), 1), 100);
begin
    if auth.uid() is null then
        raise exception 'Sign in to view the global leaderboard.';
    end if;

    return query
    with per_user as (
        select
            d.user_id,
            sum(
                (
                    select count(*) * 10
                    from jsonb_each(
                        case
                            when jsonb_typeof(d.lesson->'answers') = 'object'
                                then d.lesson->'answers'
                            else '{}'::jsonb
                        end
                    ) as answer
                    where answer.value->>'correct' = 'true'
                )
                + (
                    select count(*) * 15
                    from jsonb_each(
                        case
                            when jsonb_typeof(d.lesson->'revision_answers') = 'object'
                                then d.lesson->'revision_answers'
                            else '{}'::jsonb
                        end
                    ) as revision_answer
                    where revision_answer.value->>'correct' = 'true'
                )
                + (
                    select count(*) * 10
                    from jsonb_each(
                        case
                            when jsonb_typeof(d.lesson->'quest_answers') = 'object'
                                then d.lesson->'quest_answers'
                            else '{}'::jsonb
                        end
                    ) as quest_answer
                    where quest_answer.value->>'correct' = 'true'
                )
            )::bigint as total_xp
        from public.study_documents as d
        group by d.user_id
    ),
    ranked as (
        select
            per_user.user_id,
            per_user.total_xp,
            row_number() over (
                order by per_user.total_xp desc, per_user.user_id asc
            ) as leaderboard_rank
        from per_user
        where per_user.total_xp > 0
    ),
    visible as (
        select
            ranked.user_id,
            ranked.total_xp,
            ranked.leaderboard_rank
        from ranked
        where ranked.leaderboard_rank <= v_limit
           or ranked.user_id = auth.uid()
        union all
        select
            auth.uid(),
            0::bigint,
            coalesce(max(ranked.leaderboard_rank), 0) + 1
        from ranked
        where not exists (
            select 1
            from ranked as own_rank
            where own_rank.user_id = auth.uid()
        )
    )
    select
        visible.leaderboard_rank,
        case
            when visible.user_id = auth.uid() then 'YOU'
            else 'ADVENTURER-' || substr(upper(md5(visible.user_id::text)), 1, 6)
        end,
        visible.total_xp,
        visible.user_id = auth.uid()
    from visible
    order by visible.leaderboard_rank, visible.user_id;
end;
$$;

revoke all on function public.list_study_global_leaderboard(integer)
    from public, anon, authenticated;
grant execute on function public.list_study_global_leaderboard(integer)
    to authenticated;

create table if not exists public.study_sessions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    document_id uuid references public.study_documents (id) on delete set null,
    mode text not null default 'Pomodoro',
    minutes integer not null check (minutes between 1 and 720),
    created_at timestamptz not null default now()
);

create index if not exists study_sessions_user_recent_idx
    on public.study_sessions (user_id, created_at desc);

alter table public.study_sessions enable row level security;

drop policy if exists "Users manage their own study sessions"
    on public.study_sessions;
create policy "Users manage their own study sessions"
    on public.study_sessions
    for all
    to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

grant select, insert, delete
    on public.study_sessions
    to authenticated;
