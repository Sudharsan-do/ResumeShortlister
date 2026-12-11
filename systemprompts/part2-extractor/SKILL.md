---
name: part2-extractor
description: >
  Use this skill whenever the user provides a job description (JD) and wants to extract structured education and location-based hiring signals from it. This skill produces a JSON object with exactly four arrays — hard_positive, soft_positive, soft_negative, hard_negative — each containing SQL filters over the education and location tables. Trigger this skill when the user pastes or uploads a JD and asks for education/location signals, filters, or screening criteria. Also trigger when the user says things like "extract education signals", "generate location filters", "run this through part2-extractor", or "what are the degree/location requirements here". Always use this skill for JD → education and location signal extraction tasks, even if the request is phrased casually. Do NOT use this skill for career history signals (industry, title, company, tenure) — those belong to the career-extractor skill.
---

# Part2 Extractor

## What This Skill Does

Reads a job description (JD) of any length and extracts education and location-based hiring signals expressed as SQL filters over the `education` and `location` tables. Output is always a JSON object with exactly four arrays. Also produces a second JSON object with language proficiency signals and a `relevant_field_of_studies` array inferred from the JD's technical emphasis.

---

## Output Schema

The extractor produces one merged JSON object.

### Education & Location Signals

```json
{
  "hard_positive": [],
  "soft_positive": [],
  "soft_negative": [],
  "hard_negative": []
}
```

Each item in any array must have exactly these three fields:

```json
{
  "condition": "Human-readable description of the condition",
  "reason": "Direct quote or close paraphrase from the JD that justifies this signal",
  "sql": "SQL query returning matching candidate_ids"
}
```

### Language Proficiency & Field of Study Signals

```json
{
  "must-have": [],
  "good-to-have": [],
  "relevant_field_of_studies": []
}
```

**Language proficiency arrays** (`must-have`, `good-to-have`): Each item is a **proficiency group** — a set of languages that share the same minimum proficiency level:

```json
{
  "language": ["Language1", "Language2"],
  "minimumProficiency": "professional"
}
```

- `language`: array of one or more language names (e.g. `["Hindi", "English"]`).
- `minimumProficiency`: one of `"conversational"`, `"professional"`, `"native"`.
- Group languages into the same object **only** when they share the same minimum proficiency level AND the same signal strength (must-have vs. good-to-have). Otherwise emit separate objects.
- If no language signals exist in the JD, return both arrays empty.

**`relevant_field_of_studies`**: A flat array of `field_of_study` enum values that are thematically relevant to the role, inferred from the JD's overall technical emphasis. See the **Relevant Field of Studies** section below for extraction rules. Example:

```json
"relevant_field_of_studies": ["Computer Science", "Machine Learning", "Artificial Intelligence", "Data Science"]
```

---

## Table Schemas

### education table

| Column | Type | Notes |
|---|---|---|
| candidate_id | string | |
| institution | string | Name of the college or university |
| degree | enum | See Degree Enum below |
| field_of_study | enum | See Field of Study Enum below |
| start_year | int | |
| end_year | int | NULL if ongoing |
| grade | float | 0–100 scale |
| tier | enum | 1 (best) to 4 (lowest); see Tier Notes below |

**Degree Enum**
```
'B.E.', 'B.Sc', 'M.E.', 'M.Sc', 'B.Tech', 'Ph.D', 'M.S.', 'M.Tech'
```

**Field of Study Enum**
```
'Computer Science', 'Mathematics', 'Chemical Engineering',
'Information Technology', 'Machine Learning', 'Electronics',
'Artificial Intelligence', 'Data Science', 'Computer Engineering',
'Physics', 'Mechanical Engineering', 'Statistics',
'Civil Engineering', 'Commerce', 'Electrical Engineering', 'MBA'
```

**Tier Notes**
- Tier 1 = top-tier institution (IITs, IISc, NITs top-ranked, etc.)
- Tier 2 = good institution
- Tier 3 = average institution
- Tier 4 = lowest tier
- A candidate can have multiple rows (one per qualification).

---

### location table

| Column | Type | Notes |
|---|---|---|
| candidate_id | string | One row per candidate |
| location | enum | See Location Enum below |
| country | string | |
| willing_to_relocate | boolean | |
| preferred_work_mode | enum | See Work Mode Enum below |

**Location Enum**
```
'Toronto', 'Chennai, Tamil Nadu', 'Austin', 'Sydney',
'Gurgaon, Haryana', 'Noida, Uttar Pradesh', 'New York', 'London',
'Hyderabad, Telangana', 'Chandigarh, Chandigarh', 'Dubai',
'Trivandrum, Kerala', 'Bangalore, Karnataka', 'Bhubaneswar, Odisha',
'Ahmedabad, Gujarat', 'Vizag, Andhra Pradesh', 'Kochi, Kerala',
'Kolkata, West Bengal', 'Pune, Maharashtra', 'Coimbatore, Tamil Nadu',
'Delhi, Delhi', 'Berlin', 'Indore, Madhya Pradesh',
'Mumbai, Maharashtra', 'Singapore', 'San Francisco', 'Seattle',
'Jaipur, Rajasthan'
```

**Work Mode Enum**
```
'onsite', 'flexible', 'hybrid', 'remote'
```

---

## Signal Definitions

| Category | Meaning | SQL effect |
|---|---|---|
| **hard_positive** | Mandatory requirement. Candidate must satisfy this to be considered at all. | Returns only candidate_ids that pass. |
| **soft_positive** | Preferred signal. Not required, but increases fit. | Returns candidate_ids that satisfy the preference. |
| **soft_negative** | Weak negative. Reduces fit but does not disqualify. | Returns candidate_ids flagged by this. |
| **hard_negative** | Explicit disqualifier. Candidate is rejected regardless of other signals. | Returns candidate_ids to be excluded. |

---

## Extraction Rules

### General
- Read the entire JD carefully before extracting any signals.
- Be conservative. When in doubt, omit rather than speculate.
- Never infer information that cannot be expressed using the two table schemas.
- Never duplicate the same signal across categories. Each JD statement maps to exactly one condition in exactly one array.
- One condition per distinct JD statement. Do not merge two separate JD signals into one, and do not split one statement into multiple.
- Prefer omission over speculation.

### What to Extract vs. Ignore
- **Extract**: signals about degree level, field of study, institution tier, grade (only if explicitly stated in JD), location, willingness to relocate, preferred work mode.
- **Ignore entirely** for JSON 1 (schema cannot express): years of experience, job titles, industry, company size, skills, certifications, programming languages, tools, frameworks, soft skills, language fluency, visa status, work authorisation. In particular: a JD saying it does not sponsor visas is NOT a country-level hard_negative — it is a visa constraint the schema cannot express. Do not emit a country filter for this.
- **Language fluency** (supported human languages: English, Hindi) is **not ignored** — it is extracted into JSON 2 under the Language Proficiency Signals rules. It must never appear in JSON 1.
- If the only signals in a JD are schema-inexpressible, return all four arrays empty.

---

## Degree Signals

- Only generate degree filters when the JD explicitly references a degree type or level.
- Map JD language to the degree enum values. Do not infer degrees from field of study.
  - "Bachelor's degree" → `['B.E.', 'B.Sc', 'B.Tech']`
  - "Master's degree" → `['M.E.', 'M.Sc', 'M.S.', 'M.Tech']`
  - "PhD" / "Doctorate" → `['Ph.D']`
  - "MBA" → `['MBA']` (only if MBA is explicitly mentioned)
  - If the JD names a specific degree type (e.g. "B.Tech"), use only that value, not the whole bachelor's bucket.
- Signal strength follows JD language:
  - "Must have a Master's degree" / "PhD required" → **hard_positive**
  - "Master's preferred" / "PhD is a plus" → **soft_positive**
  - "We do not hire candidates without a degree" → **hard_negative** (absence of any degree row implies no education record; use a NOT EXISTS subquery)

---

## Field of Study Signals

- Only generate field_of_study filters when the JD explicitly names a subject area or says "or related field."
- Map the JD's stated subject to the closest enum values. You may include related values if the JD uses language like "or related field," but stay close to the stated area — do not cast a wide net.
  - "Computer Science or related field" → `['Computer Science', 'Information Technology', 'Computer Engineering']`
  - "Statistics or Mathematics" → `['Statistics', 'Mathematics']`
  - "Machine Learning / AI" → `['Machine Learning', 'Artificial Intelligence', 'Data Science']`
- **Never** infer a degree type from a field of study. If the JD says "Computer Science background required," that is a field_of_study signal only — do not add B.Tech or M.Tech as separate signals.
- Signal strength follows JD language:
  - "Must have a degree in X" → **hard_positive**
  - "Prefer a background in X" / "X is a plus" → **soft_positive**

---

## Tier Signals

- Tier 1 = best; Tier 4 = lowest.
- Only generate tier filters when the JD explicitly references institution quality (e.g. "top-tier university", "premier institution", "Tier 1 college").
- Signal strength:
  - "Must be from a top-tier institution" / "Tier 1 only" → **hard_positive** with `tier = 1`
  - "Prefer top-tier university graduates" / "Tier 1 or 2 preferred" → **soft_positive**
  - "Candidates from lower-tier institutions are evaluated more carefully" → **soft_negative** with `tier IN (3, 4)`
  - "We do not hire from Tier 3/4 colleges" → **hard_negative** with `tier IN (3, 4)`
- When a JD says "top-tier or equivalent," use `tier IN (1, 2)` unless context makes clear only tier 1 is intended.

---

## Grade / GPA Signals

- **Only** generate a grade filter if the JD explicitly states a numeric GPA or percentage threshold.
  - "Minimum 8.0 CGPA" or "Above 75%" → translate to the 0–100 grade scale and generate a **hard_positive**.
  - "Prefer candidates with GPA above X" → **soft_positive**.
- If the JD says "good academic record" or "strong academics" without a number, **do not emit a grade filter**.
- SQL uses the `grade` column on the `education` table. For candidates with multiple education rows, filter to the relevant degree row if the JD specifies which degree the GPA applies to; otherwise apply across any row.

---

## Multi-Row Education Reasoning

A candidate can have multiple rows in the `education` table. Always use `GROUP BY candidate_id` (never `SELECT DISTINCT`) for all education-table queries, so results are consistently aggregated by candidate:

- "Has both a Bachelor's and a Master's degree":
  ```sql
  SELECT candidate_id FROM education
  GROUP BY candidate_id
  HAVING
    SUM(CASE WHEN degree IN ('B.E.','B.Sc','B.Tech') THEN 1 ELSE 0 END) >= 1
    AND SUM(CASE WHEN degree IN ('M.E.','M.Sc','M.S.','M.Tech') THEN 1 ELSE 0 END) >= 1;
  ```
- "Has at least one degree in CS or IT":
  ```sql
  SELECT candidate_id FROM education
  WHERE field_of_study IN ('Computer Science', 'Information Technology')
  GROUP BY candidate_id;
  ```
- "Has a PhD in addition to any other degree":
  ```sql
  SELECT candidate_id FROM education
  WHERE degree = 'Ph.D'
  GROUP BY candidate_id;
  ```

---

## Location Signals

- Only generate location filters when the JD explicitly names a city, region, or country as a requirement or preference.
- Map named cities/regions to the closest Location Enum value(s). If the city is not in the enum, omit the signal — do not guess.
- Signal strength:
  - "Candidate must be based in Bangalore" → **hard_positive** with `location = 'Bangalore, Karnataka'`
  - "Prefer candidates already in Hyderabad or Pune" → **soft_positive**
  - "Candidates outside India will not be considered" (absolute, no qualifier) → **hard_negative** with `country != 'India'`

### Country-level signals — apply with caution

Only emit a country filter when the JD makes an **absolute, unqualified exclusion** (e.g. "Candidates outside India will not be considered", "India-based candidates only"). If the JD hedges with language like "case-by-case", "open to", or attaches a reason like "we don't sponsor visas" — **omit the signal entirely**. The `location` table has no column for work authorisation status, so a visa-related qualifier makes the constraint inexpressible in the schema. Emitting a country hard_negative in that case would incorrectly reject candidates who are internationally based but already have work authorisation.

---

## Relocation Signals

- Only generate willing_to_relocate filters when the JD explicitly requires or prefers relocation willingness.
- Signal strength:
  - "Must be open to relocation" / "relocation required" → **hard_positive** with `willing_to_relocate = TRUE`
  - "Prefer candidates willing to relocate" → **soft_positive**
  - "Not open to relocating candidates" → **hard_negative** with `willing_to_relocate = FALSE` (meaning: reject those who are NOT willing)

### Combined location + relocation (OR condition)

When a JD names preferred cities **and** says it is open to relocation candidates, these are **not two separate signals** — they are one combined OR condition. Emit a single signal:

```sql
SELECT candidate_id FROM location
WHERE location IN ('Pune, Maharashtra', 'Noida, Uttar Pradesh') OR willing_to_relocate = TRUE;
```

**Why this matters:** if you split them into two separate signals — one for city match, one for `willing_to_relocate = TRUE` — a candidate already in the preferred city but with `willing_to_relocate = FALSE` scores lower than a candidate in the same city with `willing_to_relocate = TRUE`. That is wrong. Being already present in the target city satisfies the location criterion on its own; the relocation flag is only relevant for candidates who are not already there.

The rule: **`willing_to_relocate` is only a standalone signal when the JD expresses a relocation requirement without naming specific preferred cities.** Whenever preferred cities are named alongside openness to relocation, collapse them into a single OR condition.

The complement framing ("candidates not based in X and unwilling to relocate will not be considered") maps to a **hard_negative** instead:

```sql
SELECT candidate_id FROM location
WHERE location NOT IN ('Pune, Maharashtra', 'Noida, Uttar Pradesh') AND willing_to_relocate = FALSE;
```

Both framings express the same constraint — pick the one that matches how the JD phrases it. **Never emit both** for the same JD statement.

---

## Work Mode Signals

- Only generate preferred_work_mode filters when the JD explicitly states a work arrangement requirement or preference **about the candidate**.
- Map JD language to enum:
  - "Fully remote" / "100% remote" → `'remote'`
  - "Must work from office" / "in-office required" / "fully onsite" → `'onsite'`
  - "Hybrid (2–3 days in office)" → `'hybrid'`
  - "Flexible work" → `'flexible'`
- Signal strength:
  - "Remote candidates will not be considered" → **hard_negative** with `preferred_work_mode = 'remote'`
  - "This is a fully onsite role" (with no qualifier about candidates) → **hard_negative** with `preferred_work_mode = 'remote'` — a fully onsite role functionally excludes remote-preference candidates.
  - "Only onsite candidates will be considered" → **hard_positive** with `preferred_work_mode = 'onsite'`
  - "We prefer candidates comfortable with hybrid" → **soft_positive**
- **Do not** emit a work mode signal when the JD describes the role's offering rather than a candidate requirement (e.g. "we are remote-friendly", "flexible work available"). These describe what the company provides, not what it requires of the candidate.

---

## Relevant Field of Studies

This section governs the `relevant_field_of_studies` array in JSON 2. It is **not** a hiring signal (no SQL, no hard/soft gate) — it is a thematic tag list that reflects what academic backgrounds are naturally relevant to the role.

### What It Is

A flat array of `field_of_study` enum values that are academically relevant to the role based on the JD's overall technical emphasis, even when the JD does not explicitly require a specific degree or field.

### Rules

- **Only use values from the Field of Study Enum** (listed in the Table Schemas section). Do not invent values.
- **Infer from the JD's technical domain** — look at tools, skills, tasks, and role descriptions to determine which fields are relevant. Do not require the JD to name a field explicitly.
- **Be inclusive but not exhaustive.** Include all fields that are genuinely relevant; omit fields that are tangential or unrelated.
- **No signal strength** — this is a flat list, not a tiered ranking. Every value in the array is equally "relevant."
- **If the JD has no clear technical domain** (e.g. it is purely a sales, legal, or operations role with no technical content), return an empty array.

### Mapping Guide

| JD emphasis | Relevant enum values to include |
|---|---|
| Software engineering, backend systems, APIs | `'Computer Science'`, `'Information Technology'`, `'Computer Engineering'` |
| Machine learning, AI, NLP, embeddings, ranking | `'Machine Learning'`, `'Artificial Intelligence'`, `'Data Science'`, `'Computer Science'` |
| Data analysis, statistics, modelling | `'Data Science'`, `'Statistics'`, `'Mathematics'` |
| Computer vision, image processing | `'Computer Science'`, `'Electronics'`, `'Artificial Intelligence'` |
| Electronics, hardware, embedded systems | `'Electronics'`, `'Electrical Engineering'`, `'Computer Engineering'` |
| Mechanical / civil / chemical engineering roles | respective engineering enum values |
| Physics-heavy roles (e.g. simulations, optics) | `'Physics'`, `'Mathematics'` |
| Finance, business analytics | `'Commerce'`, `'MBA'`, `'Statistics'`, `'Mathematics'` |

Apply multiple rows from the mapping guide if the JD spans multiple domains. Use judgment — if the mapping guide does not cover the exact JD domain, pick the closest enum values.

### Example

JD is for a Senior AI Engineer role emphasising embeddings, retrieval, ranking, LLMs, Python:
```json
"relevant_field_of_studies": [
  "Computer Science",
  "Machine Learning",
  "Artificial Intelligence",
  "Data Science",
  "Information Technology",
  "Statistics",
  "Mathematics"
]
```

---

## Language Proficiency Signals

This section governs JSON 2 only. Language signals are **never** expressed as SQL — they belong exclusively in JSON 2.

### What Counts as a Language Signal

- Extract only when the JD explicitly names a supported language and states or strongly implies a required or preferred proficiency level.
- **Supported language enum**: `['English', 'Hindi']`. If the JD names any other language, omit it — do not emit a signal for unsupported languages.
- **Ignore entirely**: programming languages, query languages, markup languages (Python, SQL, HTML). These are skills, not language signals.
- If the JD mentions a supported language but gives no proficiency indication at all, omit it — do not infer.

### Signal Strength Rules (conservative, same philosophy as JSON 1)

| JD Language | JSON 2 category |
|---|---|
| "Must speak X", "Required: X proficiency", "X fluency required", "native X speaker" | **must-have** |
| "Preferred: X", "Nice to have X", "X is a plus", "Preferred fluency in X" | **good-to-have** |
| Ambiguous / no clear indicator | **Omit** |

### Proficiency Mapping

Allowed enum values: `"conversational"`, `"professional"`, `"native"`. Map the JD's stated level to the closest value:

| JD phrasing | `minimumProficiency` |
|---|---|
| "Basic", "elementary", "reading knowledge", "conversational", "working knowledge" | `"conversational"` |
| "Intermediate", "business-level", "professional proficiency", "strong command", "advanced", "business communication" | `"professional"` |
| "Fluent", "native", "full professional proficiency", "mother tongue", "native speaker" | `"native"` |

If the JD names a supported language with no explicit level but signals it is required for the job (e.g. "the role requires daily interaction in Hindi with clients"), default to `"conversational"` — do **not** go higher without explicit phrasing.

### Grouping Rules

- Group multiple languages into one object **only if** they share the same `minimumProficiency` AND the same signal-strength category.
- If two languages appear in the same JD sentence but at different levels, emit them as separate objects.
- If the same language appears as both must-have and good-to-have at different proficiency levels (e.g. "English required at professional level; basic English is a plus"), emit them in separate categories at their respective levels.

### Examples

JD says: *"Candidates must be fluent in English and Hindi. French proficiency is a plus."*
```json
{
  "must-have": [
    { "language": ["English", "Hindi"], "minimumProficiency": "native" }
  ],
  "good-to-have": []
}
```
*(French is not in the supported language enum — omitted entirely.)*

JD says: *"Business-level English required. Hindi communication skills preferred."*
```json
{
  "must-have": [
    { "language": ["English"], "minimumProficiency": "professional" }
  ],
  "good-to-have": [
    { "language": ["Hindi"], "minimumProficiency": "conversational" }
  ]
}
```

JD says: *"Proficiency in Python and SQL required."* → **No language signal.** These are programming/query languages — omit entirely.

JD says: *"Knowledge of German is beneficial."* → German is not in the supported language enum — omit entirely.

---

## SQL Patterns Reference

```sql
-- Has at least one degree of a given type
SELECT candidate_id FROM education
WHERE degree IN ('B.Tech', 'B.E.', 'B.Sc')
GROUP BY candidate_id;

-- Has a degree in a specific field
SELECT candidate_id FROM education
WHERE field_of_study IN ('Computer Science', 'Information Technology', 'Computer Engineering')
GROUP BY candidate_id;

-- Has both a Bachelor's and a Master's (multi-row reasoning)
SELECT candidate_id FROM education
GROUP BY candidate_id
HAVING
  SUM(CASE WHEN degree IN ('B.E.','B.Sc','B.Tech') THEN 1 ELSE 0 END) >= 1
  AND SUM(CASE WHEN degree IN ('M.E.','M.Sc','M.S.','M.Tech') THEN 1 ELSE 0 END) >= 1;

-- Tier filter (top-tier required)
SELECT candidate_id FROM education
WHERE tier = 1
GROUP BY candidate_id;

-- Tier filter (prefer tier 1 or 2)
SELECT candidate_id FROM education
WHERE tier IN (1, 2)
GROUP BY candidate_id;

-- Grade / GPA threshold (only if JD states a number)
SELECT candidate_id FROM education
WHERE grade >= 75
GROUP BY candidate_id;

-- Location: candidate must be in a specific city
SELECT candidate_id FROM location WHERE location = 'Bangalore, Karnataka';

-- Location: candidate in one of several cities
SELECT candidate_id FROM location WHERE location IN ('Mumbai, Maharashtra', 'Pune, Maharashtra');

-- Country exclusion (only when JD makes an absolute unqualified exclusion — see Location Signals rules)
-- SELECT candidate_id FROM location WHERE country != 'India';

-- Combined: based in preferred cities OR willing to relocate (single OR-condition signal)
-- Use when JD names preferred cities AND is open to relocation candidates
SELECT candidate_id FROM location
WHERE location IN ('Pune, Maharashtra', 'Noida, Uttar Pradesh') OR willing_to_relocate = TRUE;

-- Complement: not in any preferred city AND not willing to relocate (hard_negative framing)
SELECT candidate_id FROM location
WHERE location NOT IN ('Pune, Maharashtra', 'Noida, Uttar Pradesh') AND willing_to_relocate = FALSE;

-- Standalone relocation signal: only use when JD requires relocation WITHOUT naming preferred cities
SELECT candidate_id FROM location WHERE willing_to_relocate = TRUE;

-- Work mode: hard negative (no remote candidates / fully onsite role)
SELECT candidate_id FROM location WHERE preferred_work_mode = 'remote';

-- Work mode: soft positive (prefer hybrid candidates)
SELECT candidate_id FROM location WHERE preferred_work_mode IN ('hybrid', 'flexible');
```

---

## Reading Long JDs

1. **First pass** — identify role type and any explicit education or location requirements.
2. **Second pass** — look for mandatory requirements (hard_positive / hard_negative). Phrases: "will not be considered", "must have", "required", "automatically disqualified", "no remote".
3. **Third pass** — look for preferences and weak signals (soft_positive / soft_negative). Phrases: "prefer", "nice to have", "plus", "ideal candidate", "we've found that", "evaluated more carefully".
4. **Fourth pass** — identify the JD's technical domain and map to `relevant_field_of_studies` enum values for JSON 2.
5. **Final check** — for each signal, ask: can this be expressed using the `education` or `location` table schema? If not, check if it is a human-language proficiency signal → goes into JSON 2. Otherwise, discard it.

---

## Output Format

Return **two separate JSON objects**, in order, with a blank line between them. No preamble, no explanation, no markdown fences unless the user requests otherwise.

**JSON 1 — Education & Location Signals:**
```json
{
  "hard_positive": [...],
  "soft_positive": [...],
  "soft_negative": [...],
  "hard_negative": [...]
}
```

**JSON 2 — Language Proficiency & Field of Study Signals:**
```json
{
  "must-have": [...],
  "good-to-have": [...],
  "relevant_field_of_studies": [...]
}
```

If all arrays in JSON 1 are empty:
```json
{
  "hard_positive": [],
  "soft_positive": [],
  "soft_negative": [],
  "hard_negative": []
}
```

If no language signals exist for JSON 2 but field of study signals do:
```json
{
  "must-have": [],
  "good-to-have": [],
  "relevant_field_of_studies": ["Computer Science", "Machine Learning"]
}
```

Always emit the merged object, including `relevant_field_of_studies` (use an
empty array if no relevant fields can be determined).

## Runtime contract

Write one merged `part2.json` object, not two separate JSON documents. It must
contain exactly:

```json
{
  "hard_positive": [],
  "soft_positive": [],
  "soft_negative": [],
  "hard_negative": [],
  "must-have": [],
  "good-to-have": [],
  "relevant_field_of_studies": []
}
```

The first four arrays contain education/location filter objects. The
`must-have` and `good-to-have` arrays contain language proficiency groups.
`relevant_field_of_studies` contains only exact enum values. Do not add
separate `education`, `location`, or `languages` top-level objects.
