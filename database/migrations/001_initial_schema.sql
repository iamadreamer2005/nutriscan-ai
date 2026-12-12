-- ============================================================================
-- NutriScan AI — 001 initial schema (idempotent)
--
-- Derived from database/schema.sql + database/policies.sql. This single file
-- creates every table, index, the updated_at trigger and all RLS policies.
-- It is safe to run more than once: tables/indexes use IF NOT EXISTS, policies
-- and the trigger are dropped before being recreated, and the trigger function
-- uses CREATE OR REPLACE. No data is deleted on re-run.
--
-- Run in Supabase Dashboard -> SQL Editor -> New query (or via psql).
-- Requires the "pgcrypto" extension for gen_random_uuid() (Supabase has it).
-- ============================================================================

create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------------------
-- profiles: one row per authenticated user
-- ---------------------------------------------------------------------------
create table if not exists public.profiles (
    user_id             uuid primary key references auth.users (id) on delete cascade,
    email               text,
    name                text check (char_length(name) <= 80),
    age                 integer check (age is null or (age between 1 and 120)),
    age_group           text check (
                            age_group is null or age_group in (
                                'child_under_5','child_5_12','teen_13_17',
                                'adult_18_29','adult_30_44','adult_45_59','senior_60_plus'
                            )
                        ),
    height_cm           numeric(5,1) check (height_cm is null or (height_cm between 50 and 250)),
    dietary_preference  text check (
                            dietary_preference is null or dietary_preference in (
                                'omnivore','vegetarian','vegan','eggetarian','pescatarian',
                                'jain','gluten_free','dairy_free','low_carb','other'
                            )
                        ),
    allergies           text[] not null default '{}',
    activity_level      text check (
                            activity_level is null or activity_level in (
                                'sedentary','light','moderate','active','very_active'
                            )
                        ),
    nutrition_goals     text[] not null default '{}',
    health_conditions   text[] not null default '{}',
    health_data_consent boolean not null default false,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now(),
    constraint health_conditions_require_consent
        check (cardinality(health_conditions) = 0 or health_data_consent)
);

comment on table public.profiles is
    'NutriScan AI user preferences. health_conditions may only be stored with explicit consent.';

-- ---------------------------------------------------------------------------
-- products: cache of Open Food Facts payloads (shared, read-only for users).
-- cached_at is always written by the backend; TTL is PRODUCT_CACHE_TTL_HOURS.
-- ---------------------------------------------------------------------------
create table if not exists public.products (
    barcode     text primary key check (barcode ~ '^[0-9]{8,14}$'),
    payload     jsonb not null,
    cached_at   timestamptz not null default now()
);

comment on table public.products is
    'Server-side cache of normalised Open Food Facts products. Writes are service-role only. cached_at is always stored; TTL is configurable.';

-- ---------------------------------------------------------------------------
-- scans: one row per analysis saved by a user
-- ---------------------------------------------------------------------------
create table if not exists public.scans (
    id                 uuid primary key default gen_random_uuid(),
    user_id            uuid not null references auth.users (id) on delete cascade,
    barcode            text,
    product_name       text not null check (char_length(product_name) between 1 and 200),
    brand              text,
    image_url          text,
    score              integer check (score is null or (score between 0 and 100)),
    score_category     text,
    completeness_pct   numeric(5,1) check (
                            completeness_pct is null or (completeness_pct between 0 and 100)
                       ),
    generated_by       text check (generated_by is null or generated_by in ('nvidia_nim','rule_based')),
    is_sample_data     boolean not null default false,
    product_snapshot   jsonb not null,
    score_snapshot     jsonb not null,
    analysis_snapshot  jsonb not null,
    created_at         timestamptz not null default now()
);

comment on table public.scans is
    'Per-user saved analyses. Each row belongs to exactly one user and is protected by RLS. An insufficient-data assessment stores score = null with scored = false in score_snapshot.';

-- ---------------------------------------------------------------------------
-- Indexes for the queries the API actually runs
-- ---------------------------------------------------------------------------
create index if not exists scans_user_created_idx
    on public.scans (user_id, created_at desc);

create index if not exists scans_barcode_idx
    on public.scans (barcode);

create index if not exists scans_category_idx
    on public.scans (score_category);

create index if not exists products_cached_at_idx
    on public.products (cached_at desc);

create index if not exists profiles_email_idx
    on public.profiles (lower(email));

-- ---------------------------------------------------------------------------
-- updated_at maintenance (idempotent)
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists profiles_set_updated_at on public.profiles;
create trigger profiles_set_updated_at
    before update on public.profiles
    for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Row Level Security
-- The Flask backend uses the service-role key (bypasses RLS) but also scopes
-- every query by the verified JWT user id. These policies protect direct
-- client access through the Supabase anon key.
-- ---------------------------------------------------------------------------
alter table public.profiles enable row level security;
alter table public.scans    enable row level security;
alter table public.products enable row level security;

-- profiles: owner-only
drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own"
    on public.profiles for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "profiles_insert_own" on public.profiles;
create policy "profiles_insert_own"
    on public.profiles for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "profiles_update_own" on public.profiles;
create policy "profiles_update_own"
    on public.profiles for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "profiles_delete_own" on public.profiles;
create policy "profiles_delete_own"
    on public.profiles for delete
    to authenticated
    using (auth.uid() = user_id);

-- scans: owner-only
drop policy if exists "scans_select_own" on public.scans;
create policy "scans_select_own"
    on public.scans for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "scans_insert_own" on public.scans;
create policy "scans_insert_own"
    on public.scans for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "scans_update_own" on public.scans;
create policy "scans_update_own"
    on public.scans for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "scans_delete_own" on public.scans;
create policy "scans_delete_own"
    on public.scans for delete
    to authenticated
    using (auth.uid() = user_id);

-- products: shared read-only reference data. No client write policies:
-- only the service role writes the cache.
drop policy if exists "products_read_authenticated" on public.products;
create policy "products_read_authenticated"
    on public.products for select
    to authenticated
    using (true);

-- ============================================================================
-- End of 001_initial_schema.sql — safe to re-run.
-- ============================================================================
