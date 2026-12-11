import json
import logging
import re
import os

import duckdb
import numpy as np
import pandas as pd
import torch
from sentence_transformers import SentenceTransformer

from .term_matrix_matcher import TermMatrixMatcher
from .utils import apply_sql_signals, filter_by_table, minmax

logger = logging.getLogger(__name__)

EMBED_MODEL_NAME = "BAAI/bge-m3"
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"
EMBED_MODEL_KWARGS = {
    "model_kwargs": {"torch_dtype": torch.float16 if DEVICE == "mps" else torch.float32},
    "device": DEVICE,
}
MODELS_DIR = "./models"
EMBED_CLAIMS_PATH = "llmout/part3.json"
MAX_SEQ_LENGTH = 256

HIT_THRESHOLD = 0.25
MATCH_TAU = 0.60
INCLUDE_FULL_TEXT_UNIT = False
WEIGHT_MUST = 0.70
WEIGHT_GOOD = 0.30
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")

_EMBED_MODEL = None
_MATCHER = None


def _get_embed_model():
    global _EMBED_MODEL

    if _EMBED_MODEL is None:
        kwargs = dict(EMBED_MODEL_KWARGS)
        kwargs["cache_folder"] = MODELS_DIR
        logger.info("[career-nlp] Loading embedding model %s on %s", EMBED_MODEL_NAME, DEVICE)
        _EMBED_MODEL = SentenceTransformer(EMBED_MODEL_NAME, **kwargs)
        _EMBED_MODEL.max_seq_length = MAX_SEQ_LENGTH
        logger.info("[career-nlp] Embedding model ready: %s", EMBED_MODEL_NAME)

    return _EMBED_MODEL


def _get_matcher():
    global _MATCHER

    if _MATCHER is None:
        _MATCHER = TermMatrixMatcher(
            _get_embed_model(),
            tau=MATCH_TAU,
            threshold=HIT_THRESHOLD,
            batch_size=256,
            embedding_cache_size=100000,
            cache_path=os.path.join(MODELS_DIR, "term_matcher_cache.sqlite"),
        )

    return _MATCHER


def _load_claims(claims_json_path):
    with open(claims_json_path) as f:
        data = json.load(f)

    if "mustHave" in data or "goodToHave" in data:
        must = data.get("mustHave", [])
        good = data.get("goodToHave", [])
    else:
        career_block = data.get("career", {})
        must = career_block.get("musthave", [])
        good = career_block.get("goodtohave", [])

    return must, good


def _empty_scores():
    return pd.DataFrame(columns=["candidate_id", "score_norm_embed"])


def _split_units(text: str) -> list[str]:
    sents = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]
    if not sents:
        return [text]
    if INCLUDE_FULL_TEXT_UNIT:
        return list(dict.fromkeys(sents + [text]))
    return list(dict.fromkeys(sents))


def _compute_embedding_score(career_history, claims_json_path=EMBED_CLAIMS_PATH):
    logger.info(
        "[career-nlp] Starting semantic career scoring: %s rows, %s candidates, claims=%s",
        len(career_history),
        career_history["candidate_id"].nunique(),
        claims_json_path,
    )

    must, good = _load_claims(claims_json_path)
    all_claims = must + good
    n_must = len(must)
    n_good = len(good)

    if not all_claims:
        logger.warning("[career-nlp] No must-have or good-to-have career claims found; semantic score is empty")
        return _empty_scores()

    logger.info(
        "[career-nlp] Loaded %s claims (%s must-have, %s good-to-have)",
        len(all_claims),
        len(must),
        len(good),
    )

    unique_descs = [
        desc
        for desc in career_history["description"].unique()
        if isinstance(desc, str) and desc.strip()
    ]

    if not unique_descs:
        logger.warning("[career-nlp] No non-empty career descriptions found; semantic score is empty")
        return _empty_scores()

    matcher = _get_matcher()

    claim_evs = [
        [e for e in c.get("evidence", []) if isinstance(e, str) and e.strip()]
        for c in all_claims
    ]
    flat_evs = []
    bounds = []
    for evs in claim_evs:
        bounds.append((len(flat_evs), len(flat_evs) + len(evs)))
        flat_evs.extend(evs)

    all_units = []
    unit_starts = []
    for desc in unique_descs:
        unit_starts.append(len(all_units))
        all_units.extend(_split_units(desc))
    unit_starts = np.array(unit_starts, dtype=int)

    logger.info(
        "[career-nlp] Scoring %s units against %s evidence sentences (tau=%.2f, threshold=%.2f)",
        len(all_units),
        len(flat_evs),
        matcher.tau,
        matcher.threshold,
    )

    unit_scores = matcher.score_matrix(all_units, flat_evs)

    unit_claim = np.zeros((len(all_units), len(all_claims)), dtype=np.float32)
    for ci, (a, b) in enumerate(bounds):
        if b > a:
            unit_claim[:, ci] = unit_scores[:, a:b].max(axis=1)

    desc_claim_max = np.maximum.reduceat(unit_claim, unit_starts, axis=0)
    desc_claim_hits = (desc_claim_max >= matcher.threshold).astype(np.float32)

    dur_series = career_history["duration_months"].dropna().astype(float)
    d0 = float(dur_series.quantile(0.5)) if not dur_series.empty else 27.0
    if d0 <= 0:
        d0 = 27.0
    logger.info("[career-nlp] Computed d0 (50th percentile duration_months): %.2f", d0)

    desc_to_idx = {desc: idx for idx, desc in enumerate(unique_descs)}
    row_desc_indices = career_history["description"].map(desc_to_idx).fillna(-1).to_numpy(dtype=int)
    row_durations = career_history["duration_months"].fillna(0.0).to_numpy(dtype=np.float32)

    valid_mask = row_desc_indices >= 0
    row_claim_hits = np.zeros((len(career_history), len(all_claims)), dtype=np.float32)
    row_claim_hits[valid_mask] = desc_claim_hits[row_desc_indices[valid_mask]]

    row_claim_durations = row_durations[:, None] * row_claim_hits
    claim_col_names = [f"claim_{i}" for i in range(len(all_claims))]
    dur_df = pd.DataFrame(row_claim_durations, columns=claim_col_names)
    dur_df["candidate_id"] = career_history["candidate_id"].values

    cand_claim_dur = dur_df.groupby("candidate_id", as_index=True)[claim_col_names].sum()

    cand_claim_exp = 1.0 - np.exp(-cand_claim_dur.to_numpy(dtype=np.float32) / d0)

    if n_must > 0:
        raw_must = cand_claim_exp[:, :n_must].sum(axis=1)
        score_must = np.clip(raw_must / n_must, 0.0, 1.0)
    else:
        score_must = np.zeros(len(cand_claim_dur), dtype=np.float32)

    if n_good > 0:
        raw_good = cand_claim_exp[:, n_must:].sum(axis=1)
        score_good = np.clip(raw_good / n_good, 0.0, 1.0)
    else:
        score_good = np.zeros(len(cand_claim_dur), dtype=np.float32)

    total_weight = (WEIGHT_MUST if n_must > 0 else 0.0) + (WEIGHT_GOOD if n_good > 0 else 0.0)
    if total_weight > 0:
        w_must = (WEIGHT_MUST if n_must > 0 else 0.0) / total_weight
        w_good = (WEIGHT_GOOD if n_good > 0 else 0.0) / total_weight
    else:
        w_must, w_good = 0.0, 0.0

    final_embed_score = np.clip(w_must * score_must + w_good * score_good, 0.0, 1.0)

    out = pd.DataFrame({
        "candidate_id": cand_claim_dur.index,
        "score_norm_embed": final_embed_score,
    })

    logger.info(
        "[career-nlp] Semantic scoring complete: %s candidates scored, %s non-zero",
        len(out),
        int((out["score_norm_embed"] > 0).sum()),
    )
    return out


def score_career_history(career_history, part1):
    df = career_history.copy()
    logger.info(
        "[career] Scoring %s career rows for %s candidates (SQL + 70%% semantic NLP)",
        len(df),
        df["candidate_id"].nunique(),
    )

    queries = filter_by_table(part1, "career_history")
    logger.info("[career-sql] Applying %s career SQL signal(s)", len(queries))

    conn = duckdb.connect()
    conn.register("career_history", df)

    df["score_sql"] = apply_sql_signals(df, queries, conn)
    df["score_norm_sql"] = minmax(df["score_sql"])

    sql_scores = df.groupby("candidate_id", as_index=False).agg(score_norm_sql=("score_norm_sql", "first"))

    emb_scores = _compute_embedding_score(df)

    merged = sql_scores.merge(emb_scores, on="candidate_id", how="outer").fillna(0.0)
    merged["score"] = 0.3 * merged["score_norm_sql"] + 0.7 * merged["score_norm_embed"]

    logger.info(
        "[career] Final career scores complete: %s candidates, SQL weight=30%%, NLP weight=70%%, "
        "non-zero NLP=%s",
        len(merged),
        int((merged["score_norm_embed"] > 0).sum()),
    )
    return merged[["candidate_id", "score"]]