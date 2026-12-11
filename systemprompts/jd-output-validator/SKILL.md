---
name: jd-output-validator
description: Validates all six generated JD output files against the ranker contracts and the source JD.
---

# JD Output Validator

Audit `part1.json` through `part6.json` together against the original JD and
the runtime contracts below. This is a validation step after extraction, not a
replacement for the individual extractors.

## Required contracts

- `part1.json`: exactly `hard_positive`, `soft_positive`, `soft_negative`,
  `hard_negative`; every item has `condition`, `reason`, and valid SQL for the
  career/certification schema.
- `part2.json`: exactly `hard_positive`, `soft_positive`, `soft_negative`,
  `hard_negative`, `must-have`, `good-to-have`, and
  `relevant_field_of_studies`.
- `part3.json`: exactly `mustHave` and `goodToHave`; every claim has a
  non-empty `claim` and `evidence` list. Each evidence line must support that
  claim and be grounded in the JD.
- `part4.json`: exactly `weights`, `reasoning`, and `signals`; scorer weight
  keys must match the platform scorer and sum to `1.0`.
- `part5.json`: exactly `skills`; its four numeric weights must be
  non-negative and sum to `1.0`.
- `part6.json`: `skills` must contain `musthave`, `goodtohave`, and
  `nicetohave` cluster objects whose labels are from the closed enum.

Check that every requirement is JD-grounded, importance is consistent across
files, no unsupported fields or enum values are introduced, and no requirement
is silently duplicated or contradicted. Report errors with the file, JSON path,
and a concrete correction. Return JSON only:

```json
{
  "valid": true,
  "errors": [],
  "warnings": [],
  "cross_file_conflicts": []
}
```
