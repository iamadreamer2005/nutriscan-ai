# NutriScan AI — API Documentation

Base URL locally: `http://localhost:5000`.
Base URL on Render: `https://<your-service>.onrender.com`.

All API responses are JSON. Except for `/api/health`, `/api/ready`,
`/api/config` and `/api/auth/demo`, every endpoint requires:

```
Authorization: Bearer <Supabase access token>
```

## Error format

```json
{
  "error": {
    "code": "validation_error",
    "message": "Barcode must contain 8 to 14 digits (EAN-8, EAN-13, UPC-A or UPC-E).",
    "request_id": "6f1c2d9e-..."
  }
}
```

Every response also carries an `X-Request-ID` header. Send your own
`X-Request-ID` (1-64 safe characters) to correlate browser and server logs;
quote `error.request_id` when reporting a problem. `429` responses include a
`Retry-After` header with the number of seconds to wait.

| Status | `code` examples | Meaning |
| --- | --- | --- |
| 400 | `validation_error`, `invalid_body`, `consent_required` | Malformed or invalid input |
| 401 | `unauthorized` | Missing, expired or invalid token |
| 403 | `forbidden` | Demo mode disabled or access denied |
| 404 | `product_not_found`, `scan_not_found`, `not_found` | Resource does not exist |
| 429 | `rate_limited` | More than `RATE_LIMIT_PER_MINUTE` requests/minute from one IP |
| 500 | `internal_error` | Unexpected server error (no stack trace is returned) |
| 502 | `upstream_error` | Open Food Facts / NVIDIA unreachable |
| 503 | `storage_unavailable` | Database backend unreachable |

---

## Public endpoints

### `GET /api/health`

No auth. Liveness probe; used to confirm the process is serving traffic.

```json
{
  "status": "ok",
  "service": "NutriScan AI",
  "version": "1.0.0",
  "uptime_seconds": 42.1,
  "dependencies": {
    "storage": "supabase",
    "ai": "nvidia_nim",
    "product_database": "open_food_facts"
  }
}
```

`storage` is `supabase` or `memory`; `ai` is `nvidia_nim` or `rule_based_only`.

### `GET /api/ready`

No auth. Readiness probe used by Render/Docker. Returns `200` only when the
storage backend answers a cheap query; otherwise `503`.

```json
{
  "status": "ready",
  "version": "1.0.0",
  "checks": {
    "storage": "ok",
    "storage_backend": "supabase"
  }
}
```

When storage is unavailable the body is the same shape with
`"status": "unavailable"`, `"storage": "unavailable"` and HTTP `503`.

### `GET /api/config`

No auth. Public bootstrap values only — **never** secrets.

```json
{
  "supabase_url": "https://xxxx.supabase.co",
  "supabase_anon_key": "eyJ...",
  "demo_mode_available": false,
  "ai_enabled": true,
  "ai_model": "nvidia/nemotron-3-ultra-550b-a55b",
  "ai_reasoning_effort": "medium",
  "ai_reviewers": [
    "nutrition",
    "ingredient",
    "personalization",
    "critical",
    "council_coordinator"
  ],
  "storage_backend": "supabase",
  "app_version": "1.0.0"
}
```

### `POST /api/auth/demo`

No auth. Returns a 12-hour demo token. Enabled only when `ALLOW_DEMO_MODE=true`
(the local development default; production validation forbids it), otherwise
`403 forbidden`. The demo identity is `demo@nutriscan.local` with fixed UUID
`00000000-0000-0000-0000-0000000000d0`; local SQLite/in-memory stores auto-seed
sample scans for it on first run.

```json
{
  "token": "eyJ...",
  "token_type": "Bearer",
  "expires_in": 43200,
  "is_sample_data": true,
  "notice": "Demo mode: this account and its history contain sample data only."
}
```

---

## Authentication

### `GET /api/auth/session`

Validates the bearer token and returns the identity it encodes.

```json
{
  "user": {
    "id": "b3f1...",
    "email": "user@example.com",
    "name": "Asha",
    "avatar_url": "https://...",
    "is_demo": false
  }
}
```

---

## Profile

### `GET /api/profile`

Returns the profile for the token's user. When no row exists, `exists` is
`false` and a default profile skeleton is returned.

```json
{
  "profile": {
    "user_id": "b3f1...",
    "email": "user@example.com",
    "name": "Asha",
    "age": 21,
    "age_group": "adult_18_29",
    "height_cm": 165,
    "dietary_preference": "vegetarian",
    "allergies": ["peanuts"],
    "activity_level": "moderate",
    "nutrition_goals": ["general_health", "low_sugar"],
    "health_conditions": [],
    "health_data_consent": false
  },
  "exists": true
}
```

`health_conditions` is always returned empty unless consent was granted.

### `PUT /api/profile`

Body: any subset of the profile fields. Unknown fields are rejected.

```json
{
  "name": "Asha",
  "age": 21,
  "age_group": "adult_18_29",
  "height_cm": 165,
  "dietary_preference": "vegetarian",
  "allergies": ["peanuts"],
  "activity_level": "moderate",
  "nutrition_goals": ["general_health", "low_sugar"],
  "health_conditions": ["hypertension"],
  "health_data_consent": true
}
```

Allowed values:

* `age_group`: `child_under_5`, `child_5_12`, `teen_13_17`, `adult_18_29`,
  `adult_30_44`, `adult_45_59`, `senior_60_plus`
* `dietary_preference`: `omnivore`, `vegetarian`, `vegan`, `eggetarian`,
  `pescatarian`, `jain`, `gluten_free`, `dairy_free`, `low_carb`, `other`
* `activity_level`: `sedentary`, `light`, `moderate`, `active`, `very_active`
* `nutrition_goals`: `general_health`, `weight_loss`, `weight_gain`,
  `muscle_gain`, `heart_health`, `diabetes_awareness`, `better_digestion`,
  `high_protein`, `low_sugar`, `low_sodium`

Rules: `age` 1–120, `height_cm` 50–250. Supplying `health_conditions` without
`health_data_consent: true` returns `400 consent_required`.

Response: `{"profile": {...}, "exists": true}`.

---

## Products

### `GET /api/products/lookup?barcode=8901030895210`

Looks up a 8–14 digit barcode. Checks the server-side cache first, then Open
Food Facts. Successful lookups are cached for the next request.

```json
{
  "product": { "...": "see product object below" },
  "source": "open_food_facts",
  "cached": false
}
```

`source` is `cache` or `open_food_facts`. Unknown barcode → `404 product_not_found`.

### `GET /api/products/search?q=biscuit&limit=10`

Text search. `q` must be at least 2 characters; `limit` is clamped to 1–25.

```json
{
  "query": "biscuit",
  "count": 2,
  "results": [ { "barcode": "890...", "name": "...", "brand": "...", "image_url": "..." } ]
}
```

### `POST /api/products/manual`

Validates a user-entered product. Nothing is stored and no AI is called.

```json
{
  "name": "Home-made poha mix",
  "brand": "Kitchen",
  "barcode": "8901030895210",
  "serving_size": "40 g",
  "ingredients_text": "Rice flakes, peanuts, salt",
  "allergens": ["peanuts"],
  "is_beverage": false,
  "nutrition": {
    "energy_kcal": 380,
    "fat_g": 6.5,
    "saturated_fat_g": 1.2,
    "carbohydrates_g": 70,
    "sugars_g": 2.1,
    "protein_g": 9,
    "fiber_g": 4,
    "sodium_mg": 420
  }
}
```

At least one nutrition value is required. `201 Created` on success:

```json
{
  "product": { "...": "..." },
  "source": "manual",
  "notice": "Manual entries are not verified. Confirm values against the physical label."
}
```

Manual products carry a `data_quality_issues` entry stating the values were not
verified against the label.

### Product object

```json
{
  "barcode": "8901030895210",
  "name": "Whole Wheat Biscuits",
  "brand": "Example Foods",
  "image_url": "https://images.openfoodfacts.org/...",
  "quantity": "200 g",
  "serving_size": "30 g",
  "categories": ["en:snacks", "en:biscuits"],
  "ingredients_text": "Whole wheat flour, sugar, ...",
  "allergens": ["en:gluten"],
  "additives": ["en:e322"],
  "nutrition": {
    "energy_kcal": 450.0,
    "fat_g": 15.0,
    "saturated_fat_g": 6.0,
    "carbohydrates_g": 65.0,
    "sugars_g": 20.0,
    "protein_g": 8.0,
    "fiber_g": 5.0,
    "sodium_mg": 400.0,
    "salt_g": 1.0,
    "fruits_veg_legumes_pct": 0.0,
    "is_beverage": true
  },
  "nutrition_per": "100g",
  "nova_group": 4,
  "nutriscore_grade": "d",
  "data_quality_issues": [],
  "nutrition_source": "Open Food Facts",
  "energy_source": "energy-kcal_100g"
}
```

`nutrition` contains **only fields that were available**. Absent fields are
omitted, not zeroed. `nutrition_per` is `100ml` for beverages, `100g` otherwise.

---

## Analysis

### `POST /api/analyze`

Full analysis. Body must contain either `barcode` or a `product` object in the
same shape as the manual product request.

```json
{ "barcode": "8901030895210" }
```

or

```json
{ "product": { "name": "...", "nutrition": { "energy_kcal": 380 } } }
```

Response:

```json
{
  "product": { "...": "..." },
  "score": {
    "score": 65,
    "category": "Moderate",
    "band_color": "#e0a400",
    "negative_points": 18,
    "positive_points": 4,
    "net_points": 14,
    "breakdown": {
      "negative": {
        "energy_kcal": {"value": 450.0, "unit": "kcal", "points": 5},
        "sugars_g": {"value": 20.0, "unit": "g", "points": 4},
        "saturated_fat_g": {"value": 6.0, "unit": "g", "points": 6},
        "sodium_mg": {"value": 400.0, "unit": "mg", "points": 3}
      },
      "positive": {
        "fiber_g": {"value": 5.0, "unit": "g", "points": 4}
      }
    },
    "missing_fields": ["fruits_veg_legumes_pct"],
    "completeness_pct": 85.7,
    "confidence": "high",
    "product_type": "solid",
    "scored": true,
    "notes": ["Fruit/vegetable/legume content was unavailable, ..."]
  },
  "analysis": {
    "generated_by": "nvidia_nim",
    "model": "nvidia/nemotron-3-ultra-550b-a55b",
    "reviewers": [
      "nutrition_reviewer",
      "ingredient_reviewer",
      "personalization_reviewer",
      "critical_reviewer",
      "council_coordinator"
    ],
    "nutrition_analysis": {"summary": "...", "highlights": [], "concerns": []},
    "ingredient_analysis": {
      "summary": "...", "processing_level": "ultra-processed",
      "notable_ingredients": [], "allergens": [], "concerns": []
    },
    "personal_suitability": {
      "verdict": "caution", "explanation": "...",
      "allergy_notes": [], "goal_notes": []
    },
    "recommendation": {
      "overall": "...", "advantages": [], "disadvantages": [],
      "alternatives": [], "consumption_guidance": "...", "conclusion": "..."
    },
    "critical_review": {
      "missing_information": [],
      "uncertainties": [],
      "overclaim_risks": [],
      "limitations": []
    },
    "council_summary": {
      "headline": "...",
      "key_observations": [],
      "practical_observations": [],
      "bottom_line": "..."
    },
    "confidence": "medium",
    "disclaimer": "...",
    "notes": []
  },
  "guidance": {
    "references": [
      {
        "id": "icmr-nin-2024",
        "source": "ICMR-NIN",
        "title": "Dietary Guidelines for Indians, 2024 (National Institute of Nutrition)",
        "effective": "2024",
        "retrieved": "2026-11-04",
        "url": "https://www.nin.res.in/",
        "note": "..."
      }
    ],
    "disclaimer": "...",
    "score_method": "Simplified Nutri-Score-inspired model. ..."
  },
  "analyzed_at": "2026-01-01T10:00:00+00:00",
  "source": "open_food_facts",
  "is_sample_data": false,
  "scan_id": "0b0e...",
  "created_at": "2026-01-01T10:00:00.123456+00:00"
}
```

Notes:

* `analysis.generated_by` is `nvidia_nim` or `rule_based`. When NVIDIA is
  unavailable the same schema is returned from the deterministic engine and a
  note explains the downgrade. The five reviewer roles are covered by one
  NVIDIA request using `reasoning_effort: "medium"`.
* A deterministic allergen/ingredient conflict always keeps
  `personal_suitability.verdict = "unsuitable"`, even if the AI returns a less
  severe verdict.
* Score bands: ≥95 Excellent, ≥75 Good, ≥50 Moderate, otherwise Poor. Fewer than
  three of the four negative nutrients (energy, sugars, saturated fat, sodium)
  produces `score.score: null` with `score.scored: false` and
  `score.category: "Insufficient data"` rather than a misleading high score.
  Such saved rows store `score = null` and `scored: false` in `score_snapshot`.
* `source` is `open_food_facts`, `cache` or `manual`.
* If persistence fails, `scan_id` is `null` and `persistence_warning` is added;
  the analysis itself is still returned.

### `POST /api/analyze/nutrition`

Score-only analysis (no AI call, nothing persisted). Same request body as
`/api/analyze`.

```json
{
  "product": { "...": "..." },
  "score": { "...": "same score object as above" },
  "source": "cache",
  "method": "Simplified Nutri-Score-inspired model (not official Nutri-Score)"
}
```

---

## History

### `GET /api/history?limit=25&offset=0`

Only the authenticated user's scans. `limit` 1–100, `offset` ≥ 0.

```json
{
  "items": [
    {
      "id": "0b0e...",
      "created_at": "2026-01-01T10:00:00+00:00",
      "barcode": "8901030895210",
      "product_name": "Whole Wheat Biscuits",
      "brand": "Example Foods",
      "image_url": "https://...",
      "score": 65,
      "score_category": "Moderate",
      "completeness_pct": 85.7,
      "generated_by": "nvidia_nim",
      "is_sample_data": false
    }
  ],
  "count": 1,
  "limit": 25,
  "offset": 0,
  "has_more": false,
  "is_sample_data": false
}
```

### `GET /api/history/{id}`

Returns the full stored record (product, score and analysis snapshots) plus
current guidance references. Another user's id returns `404 scan_not_found`.

### `DELETE /api/history/{id}`

```json
{ "deleted": true, "id": "0b0e..." }
```

### `DELETE /api/history`

Deletes all scans for the user.

```json
{ "deleted": true, "count": 12 }
```

---

## Comparison

### `POST /api/compare`

Compares exactly two saved scans owned by the authenticated user.

```json
{ "ids": ["0b0e...", "7c2a..."] }
```

Response:

```json
{
  "items": [
    {
      "id": "0b0e...",
      "product_name": "Whole Wheat Biscuits",
      "brand": "Example Foods",
      "image_url": "https://...",
      "barcode": "8901030895210",
      "created_at": "2026-01-01T10:00:00+00:00",
      "score": 65,
      "score_category": "Moderate",
      "completeness_pct": 85.7,
      "generated_by": "nvidia_nim",
      "is_sample_data": false,
      "nutrition_per": "100g",
      "nutrition": {"energy_kcal": 450, "sugars_g": 20, "...": "..."},
      "score_snapshot": {"...": "..."},
      "product": {
        "name": "Whole Wheat Biscuits",
        "brand": "Example Foods",
        "image_url": "https://...",
        "ingredients_text": "...",
        "allergens": ["gluten", "milk"],
        "ingredients_available": true
      }
    },
    {"...": "second item in the same shape"}
  ],
  "rows": [
    {
      "key": "score",
      "label": "Nutrition score",
      "unit": "/100",
      "higher_is_better": true,
      "values": [65, 24],
      "better_index": 0
    },
    {
      "key": "sugars_g",
      "label": "Sugars",
      "unit": "g",
      "higher_is_better": false,
      "values": [20, 45],
      "better_index": 0
    }
  ]
}
```

Rows are returned for score, completeness, energy, sugars, saturated fat,
sodium, fibre and protein. A missing nutrition value is `null` and is **never**
treated as zero; `better_index` is `null` unless both values are present and
different. Validation errors return `400 validation_error`; an id that does not
belong to the user returns `404 scan_not_found`.

---

## Account

### `DELETE /api/account`

Deletes the user's profile and scans. When `SUPABASE_SERVICE_ROLE_KEY` is set the
Supabase Auth user is removed as well.

```json
{
  "deleted": true,
  "auth_user_deleted": true,
  "note": null
}
```

Without the service-role key, `auth_user_deleted` is `false` and `note` explains
that the sign-in record must be removed by an administrator.

---

## Rate limits and timeouts

* `/api/*` is limited to `RATE_LIMIT_PER_MINUTE` requests per minute per host
  (default 60). Counters are shared across Gunicorn workers through a local
  SQLite store by default; the limit is still per host and per instance (add a
  shared Redis store for multiple instances). Exceeding it returns `429`.
* Request bodies are capped at 1 MB.
* Open Food Facts requests time out after `OFF_TIMEOUT_SECONDS` (default 10).
* NVIDIA requests time out after `NVIDIA_TIMEOUT_SECONDS` (default 45) and then
  fall back to the rule engine.
