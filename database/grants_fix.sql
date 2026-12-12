-- ============================================================================
-- NutriScan AI — grant API roles access to tables created in the SQL Editor
--
-- WHY: In some new Supabase projects, tables created by `postgres` in the SQL
-- Editor are NOT automatically granted to the anon / authenticated /
-- service_role roles. The Data API then answers 401/403 with
-- "permission denied for table ..." even though RLS is configured.
--
-- Run this AFTER schema.sql and policies.sql. It is safe to re-run.
-- RLS remains enabled: authenticated users can only touch their own rows,
-- and the backend's service_role key still filters by verified JWT user id.
-- ============================================================================

grant usage on schema public to anon, authenticated, service_role;

-- The backend uses the service_role key for every database operation.
grant all privileges on all tables in schema public to service_role;

-- Browser clients (RLS still applies): read own rows, write own rows.
-- products has no write policy for clients, so writes stay service-role only.
grant select, insert, update, delete on all tables in schema public to authenticated;
grant select on all tables in schema public to anon;

-- Sequences, if any are added later.
grant usage, select on all sequences in schema public to anon, authenticated, service_role;

-- Keep future tables usable too.
alter default privileges in schema public
    grant all on tables to service_role;
alter default privileges in schema public
    grant select, insert, update, delete on tables to authenticated;
alter default privileges in schema public
    grant select on tables to anon;

-- Verification (run separately in the SQL Editor):
-- select table_name, grantee, privilege_type
-- from information_schema.role_table_grants
-- where table_schema = 'public' and grantee = 'service_role'
-- order by table_name, privilege_type;
