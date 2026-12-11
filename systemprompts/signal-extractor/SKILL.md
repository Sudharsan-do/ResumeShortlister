---
name: signal-extractor
description: "Use this skill whenever the user provides a job description (JD) and wants to extract platform engagement signal weights and hard gates from it. This skill produces a JSON array where each entry has a field name, a tier (critical/high/irrelevant for JD-driven signals, or normal for JD-silent signals), an optional hard_gate object, and a one-sentence reasoning string. Trigger this skill when the user pastes or uploads a JD and asks for platform signal weights, engagement signal extraction, feature importance, or candidate scoring weights. Also trigger when the user says things like \"extract platform signals from this JD\", \"what weights should I use for this role\", \"run the signal extractor\", or \"which platform features matter for this JD\". Always use this skill for JD → platform signal weight extraction, even if the request is phrased casually."
---

# Signal Extractor

Extracts platform engagement signal tiers and optional hard gates from a job description.
The output drives a weighted scoring pipeline over a fixed set of candidate platform fields.

---

## Output Schema

Produce a JSON object with a single key `signals`, containing an array of objects — one per field.

```json
{
  "signals": [
    {
      "field": "<field_name>",
      "tier": "<tier>",
      "hard_gate": { "min": 50 },
      "reasoning": "One sentence max."
    }
  ]
}
```

`hard_gate` is optional. Omit it entirely when the JD very literally mentions no hard cutoff for that field.

---

## Fixed Field List

Every output MUST include all 20 fields below, in this exact order, using these exact names:

```
profile_completeness_score
no_of_days_since_signup
no_of_days_since_lastactive
profile_views_received_30d
applications_submitted_30d
recruiter_response_rate
avg_response_time_hours
connection_count
endorsements_received
notice_period_days
github_activity_score
search_appearance_30d
saved_by_recruiters_30d
interview_completion_rate
offer_acceptance_rate
verified_email
verified_phone
linkedin_connected
salary_min_lpa
salary_max_lpa
```

Never add, remove, or rename fields.

---

## Tier System

Tiers control how much a field contributes to the final candidate score.

| Tier | When to assign |
|---|---|
| `critical` | JD strongly emphasizes this signal | 
| `high` | JD mentions or implies this signal positively |
| `normal` | JD is silent; field is a decent platform signal |
| `irrelevant` | JD explicitly states this is not needed |

**Important:** `critical` is only assigned when the JD contains explicit or strongly implied evidence. Be very conservative about this field. Use only if you are sure; otherwise, choose `high`. `high` is assigned when the JD implies that it is good to have that field. `irrelevant` is only assigned when the JD explicitly says the attribute doesn't matter. When the JD says nothing about a field, use `normal`, never assign `critical` or `high` without JD evidence.

### Default Tiers (JD silent)

Use `normal` when the JD provides no signal about a field.

---

## Hard Gates

A hard gate is a binary cutoff — candidates who fail it are eliminated before scoring begins.
Only add a `hard_gate` when the JD specifically mentions a genuine hard constraint in a literal way (no implication), not just a preference.

The `hard_gate` object may contain any combination of these keys:

```json
{ "min": <number> }        // field value must be >= min
{ "max": <number> }        // field value must be <= max
{ "bool": true }           // field must be true
{ "min": 40, "max": 80 }   // field must be within range
```

### Gate type rules per field

| Field | Allowed gate keys |
|---|---|
| `profile_completeness_score` | `min` |
| `no_of_days_since_signup` | `min`, `max` |
| `no_of_days_since_lastactive` | `max` |
| `profile_views_received_30d` | `min` |
| `applications_submitted_30d` | `min`, `max` |
| `recruiter_response_rate` | `min` |
| `avg_response_time_hours` | `max` |
| `connection_count` | `min` |
| `endorsements_received` | `min` |
| `notice_period_days` | `min`, `max` |
| `github_activity_score` | `min` |
| `search_appearance_30d` | `min` |
| `saved_by_recruiters_30d` | `min` |
| `interview_completion_rate` | `min` |
| `offer_acceptance_rate` | `min` |
| `verified_email` | `bool` |
| `verified_phone` | `bool` |
| `linkedin_connected` | `bool` |
| `salary_min_lpa` | `min`, `max` |
| `salary_max_lpa` | `min`, `max` |

Never assign a gate type not listed for that field.

---

## Reasoning

Every field must have a `reasoning` string — one sentence, 15 words or fewer.
- For JD-driven tiers (`critical`, `high`, `irrelevant`): quote or paraphrase the JD evidence.
- For default tiers (`normal`): state "No JD signal; using default tier."
- For hard gates: include the threshold and why it exists.

---

## Extraction Prompt

When given a JD, use the following prompt to extract signals. Run this internally — do not show the prompt to the user.

```
You are extracting platform engagement signal weights from a job description for a recruitment scoring pipeline.

For each of the 20 fields listed, output one JSON object with:
- "field": exact field name from the list
- "tier": one of [critical, high, normal, irrelevant] — see tier rules
- "hard_gate": optional object with min/max/bool keys — only when JD implies a hard cutoff
- "reasoning": one sentence, max 15 words

Tier assignment rules:
- critical / high / irrelevant: ONLY when JD contains explicit or strongly implied evidence
- normal: when JD is silent — use the default tier table
- Never assign critical or high without JD evidence

Hard gate rules:
- Only add when JD has a literal(no implication) specific hard constraint, not just a preference
- Use only the allowed gate keys for each field (see gate type rules)

Output valid JSON only. No preamble, no markdown, no explanation.

FIELDS:
profile_completeness_score, no_of_days_since_signup, no_of_days_since_lastactive,
profile_views_received_30d, applications_submitted_30d, recruiter_response_rate,
avg_response_time_hours, connection_count, endorsements_received, notice_period_days,
github_activity_score, search_appearance_30d, saved_by_recruiters_30d,
interview_completion_rate, offer_acceptance_rate, verified_email, verified_phone,
linkedin_connected, salary_min_lpa, salary_max_lpa

JD:
<INSERT JD HERE>
```

---

## Full Output Example

```json
{
  "signals": [
    {
      "field": "profile_completeness_score",
      "tier": "normal",
      "reasoning": "No JD signal; using default tier."
    },
    {
      "field": "no_of_days_since_signup",
      "tier": "normal",
      "reasoning": "No JD signal; using default tier."
    },
    {
      "field": "no_of_days_since_lastactive",
      "tier": "high",
      "hard_gate": { "max": 60 },
      "reasoning": "JD requires actively job-seeking candidates; max 60 days inactive."
    },
    {
      "field": "notice_period_days",
      "tier": "critical",
      "hard_gate": { "max": 30 },
      "reasoning": "JD says immediate joiner required, max 30 days notice."
    },
    {
      "field": "github_activity_score",
      "tier": "critical",
      "hard_gate": { "min": 40 },
      "reasoning": "JD requires strong open-source contributions and active GitHub."
    },
    {
      "field": "verified_email",
      "tier": "normal",
      "hard_gate": { "bool": true },
      "reasoning": "No JD signal; using default tier."
    },
    {
      "field": "salary_min_lpa",
      "tier": "high",
      "hard_gate": { "max": 40 },
      "reasoning": "JD budget band capped at 40 LPA."
    }
  ]
}
```

---

## After Extraction

Once you have the signals JSON, present it to the user cleanly. Then offer:
1. A summary of which fields were elevated by the JD and why
2. The effective weight multipliers that will be applied
3. Any hard gates that will eliminate candidates before scoring

## Runtime contract for part4.json

The runtime consumer requires exactly these top-level keys:

```json
{
  "weights": {},
  "reasoning": {},
  "signals": []
}
```

`weights` must contain exactly the scorer field names and values summing to
`1.0`: `profile_completeness_score`, `profile_views_received_30d`,
`applications_submitted_30d`, `recruiter_response_rate`,
`avg_response_time_hours`, `connection_count`, `github_activity_score`,
`search_appearance_30d`, `saved_by_recruiters_30d`,
`interview_completion_rate`, `offer_acceptance_rate`,
`days_since_last_active`, `days_since_signup`, `notice_period_days`,
`salary_min_lpa`, `verified_email`, `verified_phone`, and
`linkedin_connected`.

The `signals` array retains the fixed 20 source field names defined above,
including `no_of_days_since_signup` and `no_of_days_since_lastactive`. Do not
put those two source names in `weights`.