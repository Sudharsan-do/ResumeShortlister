---
name: career-extractor
description: >
  Use this skill whenever the user provides a job description (JD) and wants to extract structured career-based hiring signals from it. This skill produces a JSON object with four arrays — hard_positive, soft_positive, soft_negative, hard_negative — each containing SQL filters over a candidate's career history and/or certifications. Trigger this skill when the user pastes or uploads a JD and asks for signals, filters, conditions, career extraction, or candidate screening criteria.
---

# Career Extractor

Reads a JD and extracts career-based hiring signals as SQL filters over two tables: `career_history` and `certifications`.

---

## Output Schema

```json
{
  "hard_positive": [],
  "soft_positive": [],
  "soft_negative": [],
  "hard_negative": []
}
```

Each item must have exactly:

```json
{
  "condition": "Human-readable description",
  "reason": "Direct quote or close paraphrase from the JD",
  "source_line": 42,
  "sql": "SQL query returning matching candidate_ids"
}
```

`source_line` is the 1-based line number in the JD where the signal originates. If the JD is supplied as structured JSON, count lines from the raw text. If the JD is plain text, count from line 1.

---

## Table Schema: `career_history`

| Column | Type | Notes |
|---|---|---|
| candidate_id | string | |
| company | string | Normalised (e.g. "Google") |
| title | enum | See Title Enum |
| start_date | date | |
| end_date | date | NULL when is_current = TRUE |
| duration_months | int | Always populated |
| is_current | boolean | |
| industry | enum | See Industry Enum |
| company_size | enum | See Company Size Enum |

### Title Enum
```
'Backend Engineer', 'Analytics Engineer', 'Operations Manager',
'Marketing Manager', 'Customer Support', 'Business Analyst',
'Accountant', 'HR Manager', 'Mechanical Engineer', 'Civil Engineer',
'Content Writer', 'Project Manager', 'Data Engineer', 'QA Engineer',
'Frontend Engineer', 'Software Engineer', 'Java Developer',
'Mobile Developer', 'DevOps Engineer', 'Full Stack Developer',
'Graphic Designer', 'Sales Executive', 'Recommendation Systems Engineer',
'Search Engineer', 'NLP Engineer', 'Applied ML Engineer', '.NET Developer',
'Cloud Engineer', 'Data Analyst', 'Senior Data Engineer', 'AI Specialist',
'Senior Software Engineer', 'ML Engineer', 'Senior Software Engineer (ML)',
'AI Research Engineer', 'Data Scientist', 'Junior ML Engineer',
'Computer Vision Engineer', 'Machine Learning Engineer',
'Senior Data Scientist', 'Senior AI Engineer', 'Lead AI Engineer',
'Senior NLP Engineer', 'Senior Machine Learning Engineer', 'AI Engineer',
'Senior Applied Scientist', 'Senior ML Engineer — Search & Ranking',
'Staff Machine Learning Engineer'
```

### Industry Enum
```
'IT Services', 'Paper Products', 'Manufacturing', 'Software', 'Conglomerate',
'Transportation', 'Food Delivery', 'Fintech', 'E-commerce', 'AI/ML',
'Consulting', 'EdTech', 'SaaS', 'Conversational AI', 'Voice AI', 'AdTech',
'Gaming', 'HealthTech', 'HealthTech AI', 'AI Services', 'Insurance Tech',
'Consumer Electronics', 'Internet', 'Media'
```

### Company Size Enum
```
'11-50', '51-200', '201-500', '501-1000', '1001-5000', '5001-10000', '10001+'
```

---

## Table Schema: `certifications`

**No joins between `career_history` and `certifications` are allowed, ever.**

| Column | Type | Notes |
|---|---|---|
| candidate_id | string | |
| name | enum | See Certification Name Enum |
| issuer | enum | See Certification Issuer Enum |
| year | int | |

### Certification Name Enum
```
'AWS Certified Cloud Practitioner', 'Scrum Master Certified', 'Six Sigma Green Belt',
'Deep Learning Specialization', 'NLP Specialization', 'Google Cloud Professional ML Engineer',
'LangChain for LLM Application Development', 'AWS Certified Machine Learning Specialty'
```

### Certification Issuer Enum
```
'AWS', 'Scrum Alliance', 'ASQ', 'Coursera/DeepLearning.AI', 'Google Cloud', 'DeepLearning.AI'
```

### Certification Category Reference (classification only — not a schema column)
- Cloud: `'AWS Certified Cloud Practitioner'`, `'Google Cloud Professional ML Engineer'`, `'AWS Certified Machine Learning Specialty'`
- ML/AI: `'Deep Learning Specialization'`, `'NLP Specialization'`, `'Google Cloud Professional ML Engineer'`, `'LangChain for LLM Application Development'`, `'AWS Certified Machine Learning Specialty'`
- Process/PM: `'Scrum Master Certified'`, `'Six Sigma Green Belt'`

---

## Signal Definitions

| Category | Meaning |
|---|---|
| **hard_positive** | Mandatory. Candidate must satisfy this to be considered. |
| **soft_positive** | Preferred. Increases fit score but not required. |
| **soft_negative** | Weak disqualifier. Reduces fit but does not eliminate. |
| **hard_negative** | Explicit disqualifier. Candidate is rejected. |

**Certifications restriction**: `certifications` signals may ONLY appear in `hard_positive` or `soft_positive`. Never in `soft_negative` or `hard_negative`.

---

## Extraction Rules

### General
- Read the entire JD before extracting. Disqualifiers are often buried.
- Be conservative. Omit rather than speculate.
- Never infer information that cannot be expressed using the table schema.
- One condition per distinct JD statement. No merging or splitting. Before emitting any two conditions, verify they originate from different sentences in the JD. If two conditions share the same source sentence or `reason` quote, they must become one condition or be omitted — never two.

### career_history SQL Constraint
**All `career_history` conditions must use `GROUP BY candidate_id`. Row-level `SELECT DISTINCT` queries against `career_history` are never emitted — omit the signal entirely rather than rewrite it.**

This means signals about industry, title, company size, company name, or current employment that can only be expressed as a flat row filter (`SELECT DISTINCT candidate_id FROM career_history WHERE ...`) are **not extractable** and must be dropped. Only signals expressible as aggregations across a candidate's full history qualify.

`certifications` has no such restriction — any SQL form is valid there.

### NEVER Substitute a Proxy Field
If a JD concept has no matching schema column, **omit it entirely**. Do not use a loosely-associated column as a stand-in.

Banned patterns:
- "no pure research / academic-only background" → do NOT encode as `industry = 'AI/ML' AND company_size IN (...)`. **Omit.**
- "prefer product company over consulting" → do NOT encode as `industry IN ('Software', ...)`. **Omit** unless it qualifies as an "entire career" pattern (see below).
- Compound conditions where any part is schema-inexpressible → **omit the entire signal**.

Rule: every column in your SQL must correspond to a concept the JD **literally and specifically stated**. If you have to explain why a column "kind of" represents the JD's idea, omit.

### What to Extract vs. Ignore
- **Extract from `career_history`** (grouped only): total experience thresholds, tenure/stability patterns, entire-career industry patterns, cross-functional breadth.
- **Cannot extract from `career_history`** (would require SELECT DISTINCT): has-ever-worked-in-industry, title held, company size, named company, currently working in X.
- **Extract from `certifications`**: specific named certifications (mandatory or preferred).
- **Ignore entirely** (schema cannot express): education, degree requirements, generic technology skills, programming languages, tools, frameworks, soft skills, location, visa status.

### Experience / Total Duration
- `SUM(duration_months)` = total career experience.
- "Must have at least X years" → **hard_positive**
- "Prefer X+ years" / "ideally" / "nice to have" → **soft_positive**
- If the JD explicitly says the range is not a requirement, **omit**.

```sql
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING SUM(duration_months) >= 60; -- 5 years
```

### Tenure / Stability Signals
- "Job hopping" / "frequent changes" / "want people who stay" → soft_negative:

```sql
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING AVG(duration_months) <= 18;
```

### "Entire Career" Patterns
- "Candidates who spent their entire career in X" → hard_negative:

```sql
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING COUNT(*) = SUM(CASE WHEN industry IN ('X','Y') THEN 1 ELSE 0 END);
```

- If the JD says "still considered but evaluated more carefully" → soft_negative instead.

### Cross-functional Breadth
- "Worked across multiple functions / teams / domains" → soft_positive:

```sql
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING COUNT(DISTINCT title) >= 3;
```

### Certification Signals

**Hard positive**: Only emit if the JD explicitly states a *specific named certification* is mandatory ("must hold X certification"). Generic skill requirements do NOT qualify. When in doubt, omit.

**Soft positive**: Emit a soft_positive for certifications whenever the JD mentions a relevant domain or skill — even once. Map **all** repeated skills and **all** relevant certifications into `name IN (...)` for that domain. Do not require the domain to appear in multiple sections; a single mention is sufficient. Cast the net wide — include every cert in the enum that plausibly matches the JD's domain emphasis. When in doubt, include.

Examples of what qualifies:
- JD mentions "cloud infrastructure" once → include all Cloud certs: `'AWS Certified Cloud Practitioner'`, `'Google Cloud Professional ML Engineer'`, `'AWS Certified Machine Learning Specialty'`
- JD mentions "machine learning" or "deep learning" or "NLP" once → include all ML/AI certs: `'Deep Learning Specialization'`, `'NLP Specialization'`, `'Google Cloud Professional ML Engineer'`, `'LangChain for LLM Application Development'`, `'AWS Certified Machine Learning Specialty'`
- JD mentions "agile" or "project management" or "process improvement" once → include: `'Scrum Master Certified'`, `'Six Sigma Green Belt'`

If multiple domain categories are relevant, emit one soft_positive condition per domain category (one per `name IN (...)` group), not a single merged condition.

**Negative cert language**: Never emit `soft_negative` or `hard_negative` on certifications. If the JD de-emphasises an issuer and a cert soft_positive already exists, narrow it with `issuer != 'X'`. If no cert signal exists, omit entirely.

---

## SQL Patterns Reference

```sql
-- career_history: total experience threshold
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING SUM(duration_months) >= 60; -- e.g. 5 years

-- career_history: experience in specific titles
SELECT candidate_id FROM career_history
WHERE title IN ('ML Engineer', 'Senior ML Engineer')
GROUP BY candidate_id
HAVING SUM(duration_months) >= 36; -- e.g. 3 years in those titles

-- career_history: average tenure (tenure/stability)
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING AVG(duration_months) <= 18;

-- career_history: entire career in industry (hard_negative)
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING COUNT(*) = SUM(CASE WHEN industry IN ('X','Y') THEN 1 ELSE 0 END);

-- career_history: cross-functional breadth
SELECT candidate_id FROM career_history
GROUP BY candidate_id
HAVING COUNT(DISTINCT title) >= 3;

-- certifications: specific mandatory cert (hard_positive)
SELECT DISTINCT candidate_id FROM certifications
WHERE name = 'AWS Certified Machine Learning Specialty';

-- certifications: domain preference (soft_positive)
SELECT DISTINCT candidate_id FROM certifications
WHERE name IN ('AWS Certified Cloud Practitioner', 'Google Cloud Professional ML Engineer');

-- certifications: narrowed by issuer exclusion
SELECT DISTINCT candidate_id FROM certifications
WHERE name IN ('Deep Learning Specialization', 'NLP Specialization')
AND issuer != 'Coursera/DeepLearning.AI';
```

---

## Processing Long JDs

1. **First pass** — identify role type and industry context.
2. **Second pass** — find mandatory requirements (hard_positive / hard_negative): "will not be considered", "must have", "required".
3. **Third pass** — find preferences (soft_positive / soft_negative): "prefer", "nice to have", "ideal candidate".
4. **Final check** — for each signal: can it be expressed as a `GROUP BY` on `career_history`, or any form on `certifications`? If not, discard.

Per-signal validation before emitting:
1. Is every column used *literally about* what the JD stated?
2. If the condition has multiple parts, can ALL parts be expressed in a **single SQL query**? If any part is inexpressible, or if expressing all parts would require two separate queries, discard the entire condition — do not split it into two.
3. Does the `career_history` SQL use `GROUP BY candidate_id`? If not, discard — do not rewrite.
4. Do any two conditions in your output share the same source sentence or `reason` quote? If yes, collapse them into one or discard — never emit two conditions from one JD statement.

A short, fully-justified output is correct. A long output with fabricated proxies is wrong.

---

## Output Format

Return only the JSON object. No preamble, no markdown fences unless requested.

```json
{
  "hard_positive": [...],
  "soft_positive": [...],
  "soft_negative": [...],
  "hard_negative": [...]
}
```
