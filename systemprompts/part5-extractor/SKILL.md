---
name: part5-extractor
description: Produces the skill-feature weights consumed by the candidate ranker.
---

# Skill Feature Weight Extractor

Read the complete job description and assign relative weights to the four
candidate-skill features used by the runtime scorer:

- `proficiency`
- `duration`
- `endorsements`
- `assessment`

Weights must be numeric, non-negative, and sum exactly to `1.0`. Base the
weights on explicit evidence in the JD. Do not invent candidate fields or
technology requirements here. If the JD is silent, use the neutral default
weights shown below.

## Output contract

Return JSON only, with exactly this shape and no additional keys:

```json
{
  "skills": {
    "proficiency": 0.25,
    "duration": 0.25,
    "endorsements": 0.25,
    "assessment": 0.25
  }
}
```

Before returning, verify that all four keys exist, all values are finite and
non-negative, and their sum is `1.0` within normal decimal precision.
