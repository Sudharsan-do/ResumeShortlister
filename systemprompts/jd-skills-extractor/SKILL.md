---
name: jd-skills-extractor
description: Extracts and classifies skills from a job description into a structured JSON using a fixed closed-vocabulary enum of 133 skill labels. Produces a `skills` object with three importance buckets (musthave / goodtohave / nicetohave), each containing named domain clusters grouping the matched labels. Also produces a transparent `leftout_audit` section explaining why every enum label NOT included was excluded. Includes a self-correction pass where the model re-checks its own output for mistakes before finalising. Use this skill whenever a job description is provided and the goal is to extract skills, classify required technologies/tools/domains, identify what's relevant vs irrelevant from a fixed list, build a skills rubric for ATS or resume screening, or score candidates against a JD's technical requirements. Trigger even when phrasing is casual — "what skills does this JD need", "tag this JD", "which tools are required here", "run skills extraction on this".
---

# JD Skills Extractor

Converts a job description into a structured `skills` JSON using a fixed, closed-vocabulary enum of allowed skill labels. Every label either appears in the output (in the right importance bucket and cluster) or is explained in the `leftout_audit`. Nothing is silently dropped.

---

## The skill enum (133 labels — fixed, do not expand)

Tailwind, NLP, Image Classification, Fine-tuning LLMs, Weights & Biases, Speech Recognition, Photoshop, TTS, LoRA, Apache Beam, AWS, Flask, BentoML, Milvus, GANs, Statistical Modeling, GCP, Project Management, React, TypeScript, Marketing, Kafka, JavaScript, Feature Engineering, Angular, SEO, Excel, Accounting, Kubernetes, Databricks, Node.js, Content Writing, Redux, Airflow, GraphQL, Object Detection, Webpack, Six Sigma, SAP, SQL, PowerPoint, Apache Flink, Sales, gRPC, Django, Terraform, MongoDB, Spark, Scrum, Illustrator, Java, BigQuery, Rust, HTML, Snowflake, OpenCV, Go, Spring Boot, Kubeflow, Figma, Elasticsearch, CNN, Azure, Prompt Engineering, MLOps, Python, BM25, Recommendation Systems, FastAPI, Hugging Face Transformers, PostgreSQL, Vue.js, dbt, Agile, Data Pipelines, FAISS, OpenSearch, YOLO, REST APIs, PyTorch, Qdrant, Computer Vision, Next.js, Tally, Hadoop, Salesforce CRM, Microservices, ETL, LangChain, Pinecone, Vector Search, Embeddings, Redis, Forecasting, Docker, PEFT, Data Science, Information Retrieval, CI/CD, MLflow, Machine Learning, Sentence Transformers, scikit-learn, CSS, Weaviate, Haystack, TensorFlow, Reinforcement Learning, Deep Learning, Diffusion Models, ASR, RAG, LLMs, Semantic Search, Learning to Rank, QLoRA, pgvector, Time Series, LlamaIndex, Vector Representations, Content Matching, Information Retrieval Systems, Workflow Orchestration, Natural Language Processing, Search Backend, Model Adaptation, Ranking Systems, Text Encoders, Search & Discovery, Search Infrastructure, Indexing Algorithms, Document Processing, Open-source ML libraries

This enum is closed. Never add, paraphrase, or partially match labels. If nothing fits a JD mention, leave it out rather than stretching a label's meaning.

---

## Step 1 — Extract skill mentions from the JD

Read the JD and note every technology, tool, technique, or named domain it mentions or clearly implies — anything a candidate would put on a skills list.

Two ways a skill appears:
- **Named directly**: the JD calls out a tool or language by name.
- **Implied by named examples**: when a JD lists specific products as examples under a broader ask, it's asking for the *category*. Check the enum for both category-level and product-level labels — if both exist, include both. Note: `pgvector` is a vector storage/retrieval technology and belongs in the vector DB cluster whenever a JD asks for that category, even if it isn't named explicitly.

---

## Step 2 — Map each mention to enum labels

- **Exact or near-exact match**: straightforward.
- **Conceptual match**: map to the enum label(s) most directly covering what's described.
- **One JD mention → multiple enum labels**: allowed when the enum splits something the JD treats as one concept.
- **One enum label → multiple JD mentions**: fine; it appears once in the output.
- If nothing in the enum reasonably covers a JD mention, leave it out. Document this in `leftout_audit` (see Step 5).

---

## Step 3 — Sort into importance buckets

Use the JD's own framing language, not your intuition about importance:

- **musthave**: explicit disqualifiers, "we will not move forward," "absolutely need," hard requirements.
- **goodtohave**: "won't reject you for," "would like you to have," explicitly bonus-but-optional.
- **nicetohave**: throwaway mentions, soft preferences, single-clause asides, strong contextual implication without any explicit requirement signal.

When genuinely ambiguous, default to **goodtohave** rather than musthave — overclaiming musthave penalises flexible employers.

If a label has signal in multiple buckets, place it only in the **highest-priority** bucket it qualifies for.

---

## Step 4 — Cluster within each bucket

After sorting into buckets, group the labels within each bucket into named domain clusters. Cluster names must be descriptive domain names (e.g. "Vector Search Infrastructure", "Language Model Stack", "Evaluation & Observability"). There is no fixed list of cluster names — derive them from what the labels in that bucket actually represent.

Rules:
- A cluster must have at least 2 labels. A lone label that doesn't group naturally with anything else in the same bucket can stand as its own single-label cluster with an appropriate name.
- Cluster names should be meaningful to a technical recruiter — not generic ("Misc", "Other", "General").
- Labels in a cluster should be genuinely related, not just alphabetically adjacent.

---

## Step 5 — Produce the leftout_audit

For **every enum label not included** in the output, write a one-line reason. Group these by reason type to keep the audit readable:

- **Irrelevant domain**: label is from a domain the JD never touches (e.g. "Photoshop" for an ML role).
- **Negative signal**: the JD explicitly disqualifies this skill or its practitioners.
- **No JD signal**: label is plausible for the domain but the JD never mentions or implies it.
- **Subsumed**: the concept is covered by another label already included (explain which).
- **Descriptive only**: the JD mentions the technology only to describe the current (inadequate) state, not as a candidate requirement.

Be exhaustive. Every one of the 133 enum labels must appear either in the skills output or in the leftout_audit. If you find you've silently skipped a label, that's a bug.

---

## Step 6 — Self-correction pass

Before finalising, re-read your own output and check:

1. Are all skill labels exact strings from the enum? No paraphrases, no invented labels.
2. Any label appearing in more than one bucket? Remove from the lower-priority one.
3. Any label in the audit that actually *does* have JD signal and belongs in the output? Move it.
4. Any label in the output that on reflection has no JD signal? Move it to the audit with the right reason.
5. Does every bucket's cluster structure make sense? Rename vague cluster names.
6. Is every one of the 133 enum labels accounted for — either in output or audit? If not, fix.

If you catch and fix any mistake during this pass, note what you corrected at the end of the output under a `corrections` key.

---

## Output format

```json
{
  "skills": {
    "musthave": {
      "Cluster Name A": ["Label 1", "Label 2"],
      "Cluster Name B": ["Label 3"]
    },
    "goodtohave": {
      "Cluster Name C": ["Label 4", "Label 5"]
    },
    "nicetohave": {
      "Cluster Name D": ["Label 6", "Label 7"]
    }
  },
  "leftout_audit": {
    "irrelevant_domain": {
      "Photoshop": "Design tool; JD has no design or visual work.",
      "...": "..."
    },
    "negative_signal": {
      "LangChain": "JD explicitly flags LangChain-tutorial experience as a disqualifier.",
      "...": "..."
    },
    "no_jd_signal": {
      "Redis": "Common in ML serving stacks but JD never mentions caching or this tool.",
      "...": "..."
    },
    "subsumed": {
      "Data Science": "Covered by Machine Learning (musthave); no independent signal.",
      "...": "..."
    },
    "descriptive_only": {
      "BM25": "Mentioned only to describe the current inadequate system, not as a candidate requirement.",
      "...": "..."
    }
  },
  "corrections": [
    "Moved 'TensorFlow' from goodtohave to leftout_audit (no_jd_signal) — no PyTorch vs TF signal in JD.",
    "..."
  ]
}
```

The `corrections` key is omitted if no self-corrections were made.

---

## Constraints

- Output only labels that appear **verbatim** in the enum. No exceptions.
- No label appears in more than one bucket.
- Every one of the 133 enum labels is accounted for — output or audit.
- Cluster names are generated fresh from the content; there is no fixed cluster vocabulary.
- The `leftout_audit` must be exhaustive, not a sample.

## Runtime contract

This output is `part6.json` and is consumed by `score_skills.py`. The
`skills.musthave`, `skills.goodtohave`, and `skills.nicetohave` values must be
objects whose values are arrays of exact enum labels. Keep `leftout_audit` and
optional `corrections` at the top level. Do not emit flat arrays at the bucket
keys or add unrelated top-level keys.
