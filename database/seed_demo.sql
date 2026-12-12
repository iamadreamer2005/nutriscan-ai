-- ============================================================================
-- NutriScan AI — OPTIONAL demo seed (idempotent)
--
-- This script does NOT create auth users by itself (Supabase Auth owns that
-- table). It seeds sample data ONLY for an existing demo auth user:
--   1. Prefer the fixed demo UUID 00000000-0000-0000-0000-0000000000d0, which
--      matches the local SQLite/in-memory demo account auto-seeded by the
--      backend when ALLOW_DEMO_MODE=true.
--   2. Otherwise fall back to the auth user with email demo@nutriscan.local.
--   3. If neither exists, a clear notice explains how to create that user.
--
-- The profile and the single sample scan use deterministic IDs and ON CONFLICT
-- ... DO UPDATE, so running this script twice never duplicates rows.
-- Every seeded scan is marked is_sample_data = true and scored = true.
-- The application never inserts fake scans automatically; this is an explicit
-- manual step for demonstrations only.
-- ============================================================================

do $$
declare
    demo_fixed_uid uuid := '00000000-0000-0000-0000-0000000000d0'::uuid;
    demo_scan_uid  uuid := '00000000-0000-0000-0000-0000000000d1'::uuid;
    demo_email     text := 'demo@nutriscan.local';
    demo_name      text := 'Demo User (sample data)';
    demo_uid       uuid;
    demo_scan      jsonb;
begin
    -- 1. Prefer the fixed UUID so Supabase seed data aligns with local demo mode.
    select id into demo_uid from auth.users where id = demo_fixed_uid limit 1;

    -- 2. Fall back to the canonical demo email.
    if demo_uid is null then
        select id into demo_uid from auth.users where lower(email) = lower(demo_email) limit 1;
    end if;

    if demo_uid is null then
        raise notice 'No demo auth user found. Create an auth user with email % and fixed UUID %, then re-run this script.', demo_email, demo_fixed_uid;
        raise notice 'Example (privileged SQL): select auth.admin_create_user(''{"id":"00000000-0000-0000-0000-0000000000d0","email":"demo@nutriscan.local","email_confirm":true,"user_metadata":{"name":"Demo User (sample data)"}}''::jsonb);';
        raise notice 'If auth.admin_create_user is unavailable, create the user in Supabase Authentication -> Users with email % first; this script will then find it by email.', demo_email;
        return;
    end if;

    -- Idempotent profile upsert (keyed by user_id).
    insert into public.profiles (
        user_id, email, name, age_group, dietary_preference, allergies,
        activity_level, nutrition_goals, health_data_consent
    )
    values (
        demo_uid, demo_email, demo_name, 'adult_18_29', 'vegetarian',
        array['peanut'], 'moderate', array['general_health','low_sugar'], false
    )
    on conflict (user_id) do update
        set email = excluded.email,
            name = excluded.name,
            dietary_preference = excluded.dietary_preference,
            allergies = excluded.allergies,
            nutrition_goals = excluded.nutrition_goals;

    demo_scan := '{
      "barcode": "8900000000001",
      "name": "Sample Multigrain Biscuits",
      "brand": "Sample Foods",
      "image_url": null,
      "serving_size": "30 g",
      "categories": ["en:snacks"],
      "ingredients_text": "Whole wheat flour, oats, sugar, edible vegetable oil, salt",
      "allergens": ["gluten"],
      "additives": ["e322"],
      "nutrition": {
        "energy_kcal": 470, "fat_g": 20, "saturated_fat_g": 8,
        "carbohydrates_g": 62, "sugars_g": 22, "protein_g": 7,
        "fiber_g": 5, "sodium_mg": 480
      },
      "nutrition_per": "100g",
      "data_quality_issues": ["Sample data"],
      "nutrition_source": "Sample data (not a real product)"
    }'::jsonb;

    -- Idempotent sample scan: fixed id + ON CONFLICT DO UPDATE (no duplicates).
    insert into public.scans (
        id, user_id, barcode, product_name, brand, score, score_category,
        completeness_pct, generated_by, is_sample_data,
        product_snapshot, score_snapshot, analysis_snapshot, created_at
    )
    values (
        demo_scan_uid, demo_uid, '8900000000001', 'Sample Multigrain Biscuits', 'Sample Foods',
        46, 'Moderate', 71.4, 'rule_based', true,
        demo_scan,
        '{"score":46,"category":"Moderate","completeness_pct":71.4,"scored":true,"missing_fields":["fruits_veg_legumes_pct"],"notes":["Sample data"]}'::jsonb,
        '{"generated_by":"rule_based","nutrition_analysis":{"summary":"Sample analysis for demonstration.","highlights":["Contains some fibre"],"concerns":["High sugar"]},"ingredient_analysis":{"summary":"Sample ingredient list.","processing_level":"ultra-processed","notable_ingredients":["sugar"],"allergens":["gluten"],"concerns":[]},"personal_suitability":{"verdict":"caution","explanation":"Sample suitability note.","allergy_notes":[],"goal_notes":[]},"recommendation":{"overall":"Sample recommendation.","advantages":["Fibre"],"disadvantages":["Sugar"],"alternatives":[],"consumption_guidance":"Occasional small portion.","conclusion":"Sample conclusion."},"confidence":"medium","disclaimer":"Sample data for demonstration only."}'::jsonb,
        now() - interval '1 day'
    )
    on conflict (id) do update
        set user_id = excluded.user_id,
            barcode = excluded.barcode,
            product_name = excluded.product_name,
            brand = excluded.brand,
            score = excluded.score,
            score_category = excluded.score_category,
            completeness_pct = excluded.completeness_pct,
            generated_by = excluded.generated_by,
            is_sample_data = excluded.is_sample_data,
            product_snapshot = excluded.product_snapshot,
            score_snapshot = excluded.score_snapshot,
            analysis_snapshot = excluded.analysis_snapshot;

    raise notice 'Seeded sample scan % for % (%) — sample data only, safe to re-run.',
        demo_scan_uid, demo_email, demo_uid;
end;
$$;
