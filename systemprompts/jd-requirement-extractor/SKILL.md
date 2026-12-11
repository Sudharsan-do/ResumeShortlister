---
name: jd-requirement-extractor
description: Extracts structured requirements from a job description for resume matching. Produces two different things in one output — (1) a closed-vocabulary `skills` classification, where every JD requirement is mapped onto a fixed enum of allowed skill labels and sorted into musthave/goodtohave/nicetohave, and (2) an open-ended `career` extraction, where experience patterns are written as claim+evidence pairs for cosine-similarity matching against resume prose. Use this skill whenever the user provides a job description and asks to extract requirements, classify required skills, build a resume-matching rubric, or prepare data for a candidate-screening or ATS pipeline. Also trigger when the user mentions resume matching, candidate scoring, or HyDE-based retrieval and provides or references a JD. Do not trigger for general resume writing, JD writing/editing for job postings, or interview-question generation.
---

# JD Requirement Extractor

Converts a job description into two structurally different outputs, because skills and career experience are different kinds of requirements and need different extraction logic:

- **`skills`** — a closed-vocabulary classification problem. There is a fixed, predefined list (enum) of allowed skill labels. The job is to read the JD and figure out which of those exact labels apply, sorted into `musthave` / `goodtohave` / `nicetohave`. Each bucket is just a flat list of label strings — no claims, no evidence, no free text.
- **`career`** — an open-ended extraction problem. There's no fixed vocabulary for "kinds of work history," so each requirement is written as a `{claim, evidence}` pair for cosine-similarity matching, the way resume narrative text actually reads.

Don't blur these two. The instinct to add a `claim`/`evidence` shape to skills, or to invent free-form skill labels not in the enum, both come from treating skills like career experience — but skills here are a lookup against a closed list, not a generation task.

## The skill enum

This is fixed and supplied by the user once; do not ask for it again in future sessions — use the list below every time this skill runs:

Tailwind, NLP, Image Classification, Fine-tuning LLMs, Weights & Biases, Speech Recognition, Photoshop, TTS, LoRA, Apache Beam, AWS, Flask, BentoML, Milvus, GANs, Statistical Modeling, GCP, Project Management, React, TypeScript, Marketing, Kafka, JavaScript, Feature Engineering, Angular, SEO, Excel, Accounting, Kubernetes, Databricks, Node.js, Content Writing, Redux, Airflow, GraphQL, Object Detection, Webpack, Six Sigma, SAP, SQL, PowerPoint, Apache Flink, Sales, gRPC, Django, Terraform, MongoDB, Spark, Scrum, Illustrator, Java, BigQuery, Rust, HTML, Snowflake, OpenCV, Go, Spring Boot, Kubeflow, Figma, Elasticsearch, CNN, Azure, Prompt Engineering, MLOps, Python, BM25, Recommendation Systems, FastAPI, Hugging Face Transformers, PostgreSQL, Vue.js, dbt, Agile, Data Pipelines, FAISS, OpenSearch, YOLO, REST APIs, PyTorch, Qdrant, Computer Vision, Next.js, Tally, Hadoop, Salesforce CRM, Microservices, ETL, LangChain, Pinecone, Vector Search, Embeddings, Redis, Forecasting, Docker, PEFT, Data Science, Information Retrieval, CI/CD, MLflow, Machine Learning, Sentence Transformers, scikit-learn, CSS, Weaviate, Haystack, TensorFlow, Reinforcement Learning, Deep Learning, Diffusion Models, ASR, RAG, LLMs, Semantic Search, Learning to Rank, QLoRA, pgvector, Time Series, LlamaIndex, Vector Representations, Content Matching, Information Retrieval Systems, Workflow Orchestration, Natural Language Processing, Search Backend, Model Adaptation, Ranking Systems, Text Encoders, Search & Discovery, Search Infrastructure, Indexing Algorithms, Document Processing, Open-source ML libraries

If the user later supplies a different/updated enum in conversation, treat that as a one-off override for the current session only — it does not replace the default list above. Treat the enum as a closed set: **only labels that appear in it are ever allowed to appear in the output.** Do not:
- Output a label that's a close paraphrase but not an exact match (if the enum has "Vector Search" but not "Vector Database," use "Vector Search" — don't write "Vector Database" because it sounded more natural).
- Invent a new label because nothing in the enum feels like a perfect fit. Pick the closest existing label(s) instead, or omit it if genuinely nothing fits — don't expand the vocabulary.
- Use partial or reworded versions of multi-word labels (e.g. the enum says "Fine-tuning LLMs" — match that exact string, don't write "LLM Fine-tuning").

## Step 1: Read the JD and extract skill mentions

Go through the JD and note every technology, tool, technique, or named domain it mentions or clearly implies — anything that's a *thing a candidate would have on a skills list*, as opposed to a pattern of work history (work-history patterns go in `career`, see below).

Two ways a skill can show up:
1. **Named directly**: e.g. the JD explicitly calls out a tool or language by name.
2. **Implied by a named example**: a JD that lists specific products as examples under a broader ask is asking for the *category*, not necessarily each specific product. Map this to whichever enum label(s) represent the category — check whether the enum has a general category label, specific product labels, or both, and match accordingly. If the enum has both a category label and the specific products named in the JD, include both; you're matching what's actually offered, not deciding which level of granularity is "more correct".

## Step 2: Map each extracted mention onto the closest enum label(s)

For each thing you noted in Step 1, search the enum for the best match:

- **Exact or near-exact name match** is the easy case: JD says "Kubernetes," enum has "Kubernetes" — done.
- **Conceptual match**: JD describes a capability without naming the exact enum term — map to whichever existing label(s) most directly cover what was described.
- **One JD mention can map to multiple enum labels** if the enum splits a concept the JD treats as one thing — include all that genuinely apply, don't arbitrarily pick just one.
- **One enum label can be supported by multiple JD mentions** — that's fine, it just means stronger signal for that label, but it still only appears once in the output list (no duplicates within a bucket).
- If nothing in the enum reasonably covers a skill the JD mentions, leave it out rather than forcing a loose match. A closed vocabulary means some real JD content won't have a home — that's expected, not an error to fix by stretching a label's meaning.

## Step 3: Sort each matched label into musthave / goodtohave / nicetohave

Use the JD's own framing language to decide the bucket — not your guess at how important a skill seems for the role:

- **musthave**: hard filters, explicit disqualifiers, "we will not move forward," "absolutely need," required/non-negotiable phrasing.
- **goodtohave**: "won't reject you for," "would like you to have," explicitly bonus-but-optional phrasing.
- **nicetohave**: throwaway mentions, single-clause asides, soft preferences ("ideally," "case-by-case").

If the JD doesn't use explicit signaling language, fall back on structural cues (headings like "required" vs. "bonus," or disqualifier framing vs. plus framing). When genuinely ambiguous, default to **goodtohave** rather than musthave — overclassifying into musthave causes the matcher to penalize candidates for things the employer was actually flexible on.

If a single enum label is supported by mentions in two different buckets, it only needs to appear once — in the **higher-priority bucket** it qualified for (musthave > goodtohave > nicetohave), since that's the binding requirement.

## Step 4: Assemble the `skills` section

```json
"skills": {
  "musthave": ["Label A", "Label B"],
  "goodtohave": ["Label C"],
  "nicetohave": ["Label D"]
}
```

Flat arrays of exact enum strings. No nesting, no objects, no evidence, no duplicate labels across buckets.

---

## The `career` section (separate logic — claim + evidence)

Career experience has no fixed enum, because "kinds of work history" don't reduce to a clean list the way technologies do. This section stays a generation task: extract experience patterns as `{claim, evidence}` pairs meant for cosine-similarity matching against resume prose.

### What counts as career (vs. skills)

A **skill** is a technology, tool, technique, or named domain. A **career** pattern is a kind of work history, ownership, or operating style — things like "has shipped a system end to end," "writes production code rather than only doing architecture work," "has managed or mentored a team." Some JD sentences contain both; split them, sending the technology mention through Steps 1-4 above and the experience-pattern mention through the steps below.

### Step A: Bucket career-pattern sentences

Same musthave/goodtohave/nicetohave logic as skills (JD's own framing language, default to goodtohave when ambiguous).

### Step B: Convert to atomic claims

A claim is atomic if a candidate could plausibly satisfy it independently of neighboring claims. Test: *could someone satisfy this claim while clearly failing an adjacent one?* If yes, keep separate. If no — if one always implies the other in practice — merge them.

This matters in both directions:

- **Don't over-split.** When a JD sentence lists multiple operational sub-details that all describe the same underlying pattern, that's one claim with multiple evidence lines — not separate claims.
- **Don't over-merge.** Distinct named experience patterns the JD calls out separately should stay separate even if topically related — two patterns are independently satisfiable, so they stay as two claims.
- **Split ORs into separate claims.** When the JD lists alternatives ("X **or** Y"), don't AND them into one claim that requires all of them. Write one claim per alternative so a candidate satisfying any single one passes. If the JD's phrasing would let a candidate qualify via just one branch, the branches are separate claims, not evidence lines of one merged claim.
- **Watch for claims that quietly bundle 3+ independent conditions.** A claim that packs several separable judgments into one atomic unit is a recall killer — almost no resume bullet will confirm all of them together. If a claim is accumulating this many independent qualifiers, either split it into its real components or, if the components are already covered by other claims, drop the redundant bundle rather than keep it as a stricter restatement.

### Step C: Write the claim as a plain declarative statement

No hedging, conditionals, or comparative language. Plain past/present declarative: "Has deployed machine learning systems to production" — not a question, not a contrast framing.

### Step D: Write evidence sentences

3-6 short, resume-bullet-style sentences per claim — past tense, concrete, action-verb-led, no filler — covering the realistic spread of how a real candidate might phrase having this experience. Evidence sentences must each independently support the claim as written; don't smuggle in additional sub-requirements not captured in the claim.

**Don't let evidence dilute the claim's binding requirement.** If the claim is scoped (e.g. "in production"), every evidence line should reflect that scope — either explicitly or through clearly operational language. Do not include a loose evidence line that would also be satisfied by someone who only did the non-scoped version — that silently lowers the bar below what the claim states. If the JD itself doesn't scope a requirement, keep the claim itself unscoped rather than writing a scoped claim with unscoped evidence.

Leave out of every career claim:
- **Years-of-experience numbers** — handled as a separate exact-match filter downstream, not semantic matching.
- **Location, notice period, visa, or other logistics** — not a career-experience signal; mention separately to the user if relevant, don't fold into a claim.

### Step E: Assemble the `career` section

```json
"career": {
  "musthave": [
    {"claim": "...", "evidence": ["...", "...", "..."]}
  ],
  "goodtohave": [
    {"claim": "...", "evidence": ["...", "...", "..."]}
  ],
  "nicetohave": [
    {"claim": "...", "evidence": ["...", "...", "..."]}
  ]
}
```

---

## Full output shape

```json
{
  "skills": {
    "musthave": ["...", "..."],
    "goodtohave": ["...", "..."],
    "nicetohave": ["...", "..."]
  },
  "career": {
    "musthave": [{"claim": "...", "evidence": ["...", "...", "..."]}],
    "goodtohave": [{"claim": "...", "evidence": ["...", "...", "..."]}],
    "nicetohave": [{"claim": "...", "evidence": ["...", "...", "..."]}]
  }
}
```

## Self-check before returning output

1. **Every skill label is an exact string from the provided enum** — none invented, none paraphrased.
2. **No duplicate labels within or across skill buckets.**
3. **Every career claim traces to a specific JD sentence** — nothing inferred beyond what the JD actually said.
4. **No over-split career claims** (operational sub-details collapsed into evidence, not separate claims) **and no over-merged ones** (distinct named patterns kept separate).
5. **JD-stated ORs are split into separate claims**, not AND'd into one claim requiring all alternatives at once.
6. **No claim bundles 3+ independent conditions** that a single resume bullet would rarely confirm together; split or drop redundant bundles.
7. **Evidence lines don't quietly loosen a claim's stated scope.**
8. **No years-of-experience or logistics info inside `career` claims.**
9. **Bucket assignment follows the JD's own framing language**, defaulting to goodtohave when genuinely ambiguous rather than musthave.

The skill enum is fixed and embedded above — use it by default without asking the user. Only ask if the user explicitly indicates they want to override it with a different list for the current session.
