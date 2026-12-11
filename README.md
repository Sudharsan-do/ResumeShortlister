# Lightweight Semantic Resume Shortlister

**An accessible, fast, and explainable hybrid NLP + SQL engine for shortlisting candidates from massive applicant pools without relying on blunt CGPA cutoffs or brittle keyword filters.**

---

## Why This Project Was Built

In high-volume hiring—especially university campus placements and competitive engineering roles where a single opening can attract **100,000+ applications**—manual resume review is impossible. As a result, companies and universities routinely fall back on **CGPA cutoffs** or rigid exact-keyword filters to shrink the pool.

While fast, CGPA-only shortlisting creates two major failures:
1. **False Negatives:** Strong, hands-on engineers and builders whose academic GPA falls below an arbitrary cutoff—or who describe relevant experience using different phrasing—are automatically rejected before a human ever sees their profile.
2. **False Positives:** Candidates who clear a GPA threshold or stuff keywords onto a resume pass initial screening despite lacking domain-specific depth or production impact.

**Lightweight Semantic Resume Shortlister** was built to make **accurate, holistic resume shortlisting accessible on ordinary hardware** (standard CPU or Apple Silicon MPS, with no GPU cluster or paid SaaS API required). It evaluates every candidate across **seven structured dimensions**—combining deterministic DuckDB SQL rules with clause-level semantic NLP matching and optional local LLM explanations—to surface the best-fit shortlist in an auditable, repeatable way.

---

## Key Highlights

- **Accessible & Local-First:** Runs end-to-end on local compute (`cpu` or Apple Silicon `mps`) using compact open models (`BAAI/bge-m3` + `en_core_web_sm`), with optional local Ollama reasoning (`qwen2.5:3b`).
- **Beyond Keyword Matching (`TermMatrixMatcher`):** Replaces naive full-sentence cosine similarity—which blurs important technical terms—with spaCy lemma-group extraction, KeyBERT + word-frequency salience weighting, and bidirectional coverage matching.
- **Hybrid Precision + Recall:** Combines **DuckDB SQL** filters (for hard/soft constraints like work eligibility, tenure patterns, or required credentials) with **dense semantic matching** and **exponential tenure saturation**.
- **Built for Scale:** Streams JSONL candidate records into normalized in-memory tables and persists parsed term groups and embeddings in a local **SQLite cache** (`term_matcher_cache.sqlite`) so repeated runs skip redundant computation.
- **Transparent & Explainable:** Outputs deterministic rankings (`candidate_id,rank,score`) alongside optional recruiter-ready natural-language justifications (`submission_with_reasoning.csv`, `top_100_reasoning.json`).

---

## Architecture Overview

```mermaid
flowchart LR
    JD["Job Description (.docx)"] -->|extract_jd.py| JDJ["Structured JD (jd.json)"]
    JDJ -->|Extractor Prompts| SIG["Signal Contracts (part1-part6.json)"]
    CAND["Candidate Pool (candidates.jsonl)"] -->|loader.py| FILT["Active / Open-to-Work Filter"]

    FILT --> CAR["Career History (30% SQL + 70% BGE-M3 NLP)"]
    FILT --> SKL["Skills (Tiered Clusters + Decay)"]
    FILT --> LOC["Location & Work Mode (DuckDB SQL)"]
    FILT --> PLT["Platform & Engagement (Log-Weighted Gates)"]
    FILT --> EDU["Education (SQL + Quantile GPA + FoS)"]
    FILT --> CRT["Certifications (DuckDB SQL)"]
    FILT --> LNG["Languages (Must / Good Proficiency)"]

    SIG --> CAR & SKL & LOC & PLT & EDU & CRT & LNG
    CAR & SKL & LOC & PLT & EDU & CRT & LNG --> AGG["Weighted Aggregator (aggregate.py)"]
    AGG --> CSV["Top-K Shortlist (submission.csv)"]
    AGG -->|Optional Ollama| EXP["Recruiter Reasoning (explain.py)"]
```

---

## How the Scoring Pipeline Works

### 1. Ingestion & Pre-Filtering (`rank/loader.py`)
Candidate records are streamed from `candidates.jsonl` into six normalized Pandas DataFrames (`profiles`, `skills`, `career`, `certifications`, `education`, `languages`). Candidates whose `open_to_work_flag` is false are filtered out before any scoring runs.

### 2. Seven-Category Multi-Signal Scoring

| Category | Default Weight | Module | Scoring Logic |
|---|---:|---|---|
| **Career History** | `0.36` | `rank/score_career.py` | **30% DuckDB SQL signals** (trajectory & domain checks) + **70% Semantic NLP** (`TermMatrixMatcher` matching job descriptions against JD evidence claims with duration saturation). |
| **Skills** | `0.35` | `rank/score_skills.py` | Combines skill proficiency (`beginner`–`expert`), log-scaled `duration_months` & `endorsements` (99th-percentile capped), and z-normalized `assessment_score` using weights in `part5.json`, then scores tiered JD skill clusters (`musthave` `0.6`, `goodtohave` `0.3`, `nicetohave` `0.1`) with diminishing-returns decay ($\alpha = 0.5$). |
| **Location** | `0.12` | `rank/score_location.py` | DuckDB SQL evaluation across city, country, willingness to relocate, and preferred work mode. |
| **Platform Signals** | `0.09` | `rank/score_platform.py` | Applies exponential knockback hard gates (`min`/`max` thresholds) and blends continuous activity/responsiveness/salary metrics (via log-weighted geometric mean) with verified boolean signals (`part4.json`). |
| **Education** | `0.05` | `rank/score_education.py` | Blends DuckDB SQL rules (`0.65`), quantile-normalized CGPA/percentage grades + institution tier + relevant field-of-study score (`0.25`), and their interaction (`0.10`). |
| **Certifications** | `0.02` | `rank/score_certifications.py` | DuckDB SQL matching against role-relevant certifications (`part1.json`). |
| **Languages** | `0.01` | `rank/score_languages.py` | Evaluates `must-have` (`0.7`) and `good-to-have` (`0.3`) language proficiency (`conversational`, `professional`, `native`); failing any `must-have` requirement zeros the language score. |

### 3. Deep Dive: Clause-Level Semantic Matching (`rank/term_matrix_matcher.py`)

Standard sentence embeddings often assign high similarity to unrelated roles simply because they share generic boilerplate words (*"designed and deployed scalable production systems"*). `TermMatrixMatcher` solves this through four targeted steps:

1. **Linguistic Term Grouping:** Splits each career description into sentences and uses spaCy (`en_core_web_sm` with a custom `merge_hyphens` component) to extract lemmatized content tokens (`NOUN`, `PROPN`, `ADJ`, `VBG`), filtering filler words and grouping slash/comma/or-separated alternatives (e.g., `Pinecone / Qdrant / Weaviate`) into OR-groups.
2. **Salience Weighting (`wordfreq+keybert`):** Weights each term by combining corpus rarity (`zipf_frequency`) with KeyBERT sentence-level cosine alignment so rare domain terms carry more weight than generic verbs.
3. **Thresholded Bidirectional Coverage:** Encodes terms and sentences with **`BAAI/bge-m3`** (auto-using Apple Silicon `mps` in `float16` or `cpu` in `float32`, `max_seq_length=256`). Pairwise term similarities below $\tau = 0.60$ are zeroed out, rescaled to $[0, 1]$, max-pooled per alternative group, and averaged across premise coverage and hypothesis coverage (hit threshold `0.25`).
4. **Duration-Weighted Saturation:** Scales matched claims by the candidate's duration in relevant roles using exponential saturation:
   $$1 - e^{-\text{matched\_months} / d_0}$$
   where $d_0$ is the median job duration across the dataset (defaulting to `27.0` months if unavailable), aggregated as `70%` must-have claims + `30%` good-to-have claims.

### 4. Deterministic Aggregation & Explainability
- `rank/aggregate.py` computes the weighted sum across all seven `[0, 1]` min-max normalized category scores and sorts deterministically by `final_score` descending, then `candidate_id` ascending.
- `rank/explain.py` optionally sends structured candidate score breakdowns to a local Ollama instance (`qwen2.5:3b` by default) across parallel worker threads to generate concise 2–3 sentence recruiter explanations.

---

## JD Extraction & Signal Contracts

Job descriptions are converted into structured, auditable JSON contracts stored under `llmout/`:

| File | Extractor Prompt (`systemprompts/`) | Purpose |
|---|---|---|
| `part1.json` | `career-extractor` | Career history & certification SQL rules (`hard_positive`, `soft_positive`, `soft_negative`, `hard_negative`) |
| `part2.json` | `part2-extractor` | Education, location SQL rules, relevant fields of study, & language proficiency requirements |
| `part3.json` | `jd-career-extractor` | `mustHave` & `goodToHave` career claims with concrete evidence sentences for semantic NLP |
| `part4.json` | `signal-extractor` | Platform engagement feature weights & exponential hard gates |
| `part5.json` | `part5-extractor` | Skill feature weights (`proficiency`, `duration`, `endorsements`, `assessment`) |
| `part6.json` | `jd-skills-extractor` | Tiered JD skill clusters (`musthave`, `goodtohave`, `nicetohave`) |

Use `jd-output-validator` in `systemprompts/` to verify schema consistency across all six files before ranking.

---

## Quickstart

### Option A: Run with Docker (Recommended for Reproducibility)

**1. Build and run core ranking (no Ollama required):**
```bash
docker compose run --rm shortlister
```
This mounts `./data`, `./llmout`, `./models`, and `./output`, downloads/caches `BAAI/bge-m3` into `./models` on first run, and writes `output/submission.csv`.

**2. Run with custom arguments (e.g., top 50 candidates):**
```bash
docker compose run --rm shortlister \
  rank.py --candidates data/candidates.jsonl --out output/top50.csv --top-k 50 --no-explain
```

**3. Extract a JD `.docx` inside Docker:**
```bash
docker compose run --rm shortlister \
  extract_jd.py --docx data/job_description.docx --out data/jd.json
```

**4. Run with local Ollama LLM explanations (`--explain`):**
```bash
docker compose --profile explain up -d ollama
docker compose --profile explain exec ollama ollama pull qwen2.5:3b
docker compose --profile explain run --rm shortlister-explain
```

> **Tip:** Pass `--build-arg PRELOAD_EMBED_MODEL=true` during `docker build` if you want `BAAI/bge-m3` baked directly into the image for offline environments.

---

### Option B: Run Locally with Python

**Prerequisites:** Python 3.11+ (optional: [Ollama](https://ollama.com/) running locally if using `--explain`).

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies and the spaCy English pipeline
pip install -r requirements.txt requests
python -m spacy download en_core_web_sm
```

**Extract a job description (optional if `data/jd.json` is already present):**
```bash
python extract_jd.py --docx data/job_description.docx --out data/jd.json
```

**Run the ranking pipeline (fast semantic + SQL scoring only):**
```bash
python rank.py \
  --candidates data/candidates.jsonl \
  --out output/submission.csv \
  --no-explain
```

**Run with local LLM explanations (requires `ollama serve` & `ollama pull qwen2.5:3b`):**
```bash
python rank.py \
  --candidates data/candidates.jsonl \
  --out output/submission.csv \
  --model qwen2.5:3b \
  --workers 4
```

---

## CLI Reference (`rank.py`)

| Flag | Default | Description |
|---|---|---|
| `--candidates` | *(required)* | Path to input `candidates.jsonl` |
| `--out` | *(required)* | Path to write the ranked CSV (`candidate_id,rank,score`) |
| `--llmout` | `llmout` | Directory containing `part1.json`–`part6.json` |
| `--weights` | `None` | Optional JSON file overriding default category weights |
| `--top-k` | `100` | Number of top candidates to output |
| `--explain` / `--no-explain` | `--explain` | Enable or disable Ollama free-text reasoning generation |
| `--model` | `qwen2.5:3b` | Ollama model used for candidate reasoning |
| `--workers` | `4` | Worker threads for parallel reasoning generation |
| `--reasoning-out` | `<out_stem>_with_reasoning.csv` | Custom output path for CSV with reasoning column |

### Custom Category Weights
Pass a JSON file via `--weights weights.json` to adapt priorities per role:
```json
{
  "skills": 0.35,
  "location": 0.12,
  "certification": 0.02,
  "education": 0.05,
  "career_history": 0.36,
  "language": 0.01,
  "platform_signals": 0.09
}
```

---

## Outputs

- `submission.csv` — Top-K ranked shortlist with columns `candidate_id,rank,score`.
- `submission_with_reasoning.csv` — Top-K candidates with per-category score breakdowns and LLM reasoning (when `--explain` is enabled).
- `top_100_reasoning.json` — Structured JSON array of `rank`, `candidate_id`, `final_score`, and `reasoning` (when `--explain` is enabled).

---

## Project Structure

```text
.
├── rank.py                     # Main CLI entrypoint for the ranking pipeline
├── extract_jd.py               # CLI entrypoint to parse .docx job descriptions into JSON
├── requirements.txt            # Python dependencies
├── Dockerfile                  # Container image definition (Python 3.11 + spaCy)
├── docker-compose.yml          # Compose setup for core ranking + optional Ollama explainability
├── rank/
│   ├── loader.py               # Streaming JSONL parser & open-to-work pre-filter
│   ├── term_matrix_matcher.py  # Clause-level semantic matcher (spaCy + BGE-M3 + SQLite cache)
│   ├── score_career.py         # Hybrid career history scorer (30% SQL + 70% NLP)
│   ├── score_skills.py         # Feature-weighted & clustered skill scorer
│   ├── score_education.py      # SQL + quantile grade + field-of-study scorer
│   ├── score_location.py       # SQL-based location & work-mode scorer
│   ├── score_certifications.py # SQL-based certification scorer
│   ├── score_languages.py      # Must-have / good-to-have language proficiency scorer
│   ├── score_platform.py       # Exponential hard-gate & engagement signal scorer
│   ├── aggregate.py            # Weighted multi-category aggregator & deterministic ranker
│   ├── explain.py              # Multithreaded Ollama reasoning generator
│   ├── jd_extract.py           # .docx -> jd.json parser
│   ├── utils.py                # Shared scalers & DuckDB SQL signal helpers
│   └── test_term_matrix.py     # Validation test pairs for TermMatrixMatcher
├── llmout/                     # Structured JD signal contracts (part1.json - part6.json)
├── systemprompts/              # Modular JD extraction & validation prompt specifications
├── data/                       # Input candidate pool & job description files
├── models/                     # Local Hugging Face model cache & SQLite embedding cache
└── output/                     # Generated shortlists & reasoning artifacts
```

---

## Dataset & Attribution

The benchmark evaluation dataset (`data/candidates.jsonl`, comprising 100,000 candidate profiles) is taken from the **RedRob Hackathon**.
