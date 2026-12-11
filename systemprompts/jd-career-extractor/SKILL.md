---
name: jd-career-extractor
description: Extracts career evidence for part3.json. Produces top-level mustHave and goodToHave claim/evidence arrays consumed by the term-matrix career matcher.
---

# JD Career HyDE Extractor

Converts a job description into `part3.json` claim/evidence pairs meant for
term-level matching against candidate career descriptions. The `claim` is a
plain declarative statement of what the employer wants, and the `evidence`
sentences are realistic resume-bullet phrasings of qualifying experience.

This skill covers **work history and operating patterns only** — technologies, tools, and named domains belong in the skills extractor, not here. The test: if a candidate would list it on a skills section, it's a skill. If it describes *what they did or how they worked*, it's career.

---

## What counts as career (not skills)

Career patterns include things like:
- Having shipped a system end-to-end to real users
- Writing production code vs. only doing architecture
- Mentoring or leading a team
- Working at product companies vs. research labs vs. consulting firms
- Operating style (async-first, fast-moving, writing-heavy environments)

A single JD sentence often contains both a skill mention and a career pattern. Split them: route the tool/technology mention to the skills extractor, and the experience-pattern part into this skill's claim/evidence structure.

---

## Step 1 — Identify career-pattern sentences

Read the JD and collect every sentence or phrase that describes:
- A kind of work history or ownership ("has shipped," "has deployed," "has led")
- A production vs. non-production distinction
- A company-type or environment preference (startup, product company, research lab, consulting)
- An operating style expectation (writes code vs. does architecture, async, writing-heavy)
- Explicit disqualifiers based on career background

Do not collect: years of experience, location, notice period, visa, compensation — these are logistics filters, not semantic career signals.

---

## Step 2 — Bucket by importance

Use the JD's own framing language:

- **musthave**: explicit disqualifiers, "we will not move forward," hard filters on career background.
- **goodtohave**: "would like," "ideally," bonus experience that helps but doesn't disqualify.
- **nicetohave**: soft preferences, single mentions, career context that would be a plus.

Default to **goodtohave** when the JD's framing is ambiguous.

---

## Step 3 — Convert to atomic claims

A claim is atomic if a candidate could plausibly satisfy it **independently** of adjacent claims. Test: could someone clearly satisfy this claim while failing a neighbouring one? If yes, keep separate. If no, merge.

**Splitting rules:**
- JD ORs → separate claims (one per alternative, not ANDed together). A candidate satisfying any one branch passes.
- Distinct named patterns the JD calls out separately → stay separate.
- Operational sub-details of the same underlying pattern → collapse into evidence lines of one claim, not separate claims.

**Anti-patterns to avoid:**
- Over-splitting: "has worked in Python" and "has written Python production code" are the same claim — merge.
- Over-merging: "has deployed to production" and "has mentored junior engineers" are independently satisfiable — keep separate.
- Bundling 3+ independent conditions into one claim — almost no single resume bullet confirms all of them. Split or drop the redundant bundle.

---

## Step 4 — Write each claim as a plain declarative statement

- Past/present tense, active voice: "Has deployed machine learning systems to production."
- No hedging, conditionals, or comparative language.
- No years-of-experience numbers — those are handled as exact-match filters downstream.
- No location, notice period, or logistics.
- Scope the claim precisely to what the JD actually requires — don't broaden or narrow it.

---

## Step 5 — Write 3–6 evidence sentences per claim

Evidence sentences are realistic resume-bullet phrasings — past tense, concrete, action-verb-led — covering the spread of how a real qualifying candidate might express having this experience.

Rules:
- Each evidence sentence must independently support the claim as written.
- If the claim is scoped (e.g. "in production"), every evidence line must reflect that scope — either explicitly or through clearly operational language. Don't include a loose evidence line that would be satisfied by someone who only did the non-production version.
- Don't smuggle additional sub-requirements into evidence lines that aren't in the claim.
- Cover realistic variation: different industries, different scales, different role titles, different ways of phrasing the same underlying experience.

---

## Step 6 — Self-correction pass

Before finalising, re-read your own output and check:

1. Does every claim trace to a specific JD sentence or passage? If not, remove it — don't infer beyond the JD.
2. Are any claims over-split (operational sub-details that should be evidence lines)?
3. Are any claims over-merged (distinct independently-satisfiable patterns bundled together)?
4. Do any claims bundle 3+ independent conditions a single resume bullet would rarely confirm together?
5. Do any evidence lines silently lower the scope of the claim (e.g. claim says "production" but evidence allows non-production)?
6. Is any logistics information (years, location, notice) inside a claim? Remove it.
7. Does bucket assignment follow the JD's own framing, defaulting to goodtohave when ambiguous?

If you catch and fix any mistakes, note them under a `corrections` key at the end.

---

## Output format

```json
{
  "mustHave": [
      {
        "claim": "Plain declarative statement of the experience pattern.",
        "evidence": [
          "Resume bullet phrasing 1.",
          "Resume bullet phrasing 2.",
          "Resume bullet phrasing 3."
        ]
      }
    ],
  "goodToHave": [
      {
        "claim": "...",
        "evidence": ["...", "...", "..."]
      }
    ],
  "corrections": [
    "Merged 'has written Python' and 'has written production Python code' — same claim.",
    "..."
  ]
}
```

The `corrections` key is omitted if no self-corrections were made.

---

## Constraints

- Every claim traces to a specific JD sentence — nothing inferred beyond what the JD states.
- No years-of-experience, location, notice period, or logistics in any claim or evidence line.
- ORs in the JD are split into separate claims, not ANDed.
- Evidence lines never silently broaden or narrow the claim's stated scope.
- No claim bundles 3+ independently satisfiable conditions.
- Bucket assignment follows the JD's framing language; ambiguous cases default to goodtohave.
- The production consumer reads only the top-level `mustHave` and `goodToHave`
  arrays. Do not wrap them inside a `career` object and do not emit a
  `nicetohave` array.
- Emit valid JSON only. Preserve the exact camelCase keys `mustHave` and
  `goodToHave`.

## Matching quality requirements

The downstream career matcher compares each candidate description against the
evidence lines at the term level, not by keyword overlap alone. Write claims
and evidence so that semantic and technical equivalents can match while
unrelated roles remain distinct:

- Use precise action, responsibility, domain, and seniority language. Do not
  treat adjacent careers (for example, generic backend development and search
  ranking ownership) as equivalent.
- Preserve technical distinctions such as retrieval versus collaborative
  filtering, fine-tuning versus training from scratch, and production
  deployment versus experimentation.
- For an OR requirement, put alternatives in the same claim's evidence set
  only when they are genuinely interchangeable for the JD; otherwise emit
  separate atomic claims.
- Make every evidence line independently sufficient to support its claim and
  vary wording without adding weaker or broader substitutes.
