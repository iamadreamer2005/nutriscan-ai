-- ============================================================================
-- NutriScan AI — Row Level Security
-- Run after schema.sql. These policies protect direct client access through
-- the Supabase anon key. The Flask backend uses the service-role key, which
-- bypasses RLS, so it additionally filters every query by the verified JWT
-- user id (defence in depth).
-- ============================================================================

alter table public.profiles enable row level security;
alter table public.scans    enable row level security;
alter table public.products enable row level security;

-- ---------------------------------------------------------------------------
-- profiles
-- ---------------------------------------------------------------------------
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

-- ---------------------------------------------------------------------------
-- scans
-- ---------------------------------------------------------------------------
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

-- ---------------------------------------------------------------------------
-- products: shared read-only reference data
-- ---------------------------------------------------------------------------
drop policy if exists "products_read_authenticated" on public.products;
create policy "products_read_authenticated"
    on public.products for select
    to authenticated
    using (true);

-- No insert/update/delete policies for clients: only the service role writes.

-- ---------------------------------------------------------------------------
-- Verification helper: run the queries below as two different users to prove
-- isolation. They must return only the current user's rows.
-- ---------------------------------------------------------------------------
-- select auth.uid(), count(*) from public.scans;
-- select auth.uid(), count(*) from public.profiles;
