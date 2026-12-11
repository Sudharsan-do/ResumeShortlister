import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import requests

logger = logging.getLogger(__name__)

OLLAMA_API_URL = "http://localhost:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:3b"

JD_CONTEXT = """Senior AI Engineer (Founding Team) at Redrob AI.
Key requirements:
- Deep experience in embeddings, vector databases (Pinecone, FAISS, Weaviate, pgvector), retrieval & ranking architectures, LLMs/fine-tuning.
- Experience with ranking evaluation frameworks (NDCG, MRR, MAP, A/B testing).
- Strong Python engineering with a scrappy, production-shipping attitude (5-9 years experience).
- Pune/Noida hybrid preferred, open to relocation, short notice period."""


def build_candidate_summary(cand_row: pd.Series, dfs: Dict[str, pd.DataFrame]) -> str:
    cid = cand_row["candidate_id"]
    rank = cand_row["rank"]
    score = cand_row.get("final_score", cand_row.get("score", 0.0))

    p_df = dfs.get("profiles")
    prof: Dict[str, Any] = {}
    if p_df is not None and not p_df.empty:
        p_match = p_df[p_df["candidate_id"] == cid]
        if not p_match.empty:
            prof = p_match.iloc[0].to_dict()

    c_df = dfs.get("career")
    career_items = []
    if c_df is not None and not c_df.empty:
        c_matches = c_df[c_df["candidate_id"] == cid]
        for _, row in c_matches.head(3).iterrows():
            title = row.get("title") or "Engineer"
            comp = row.get("company") or "Company"
            dur = row.get("duration_months")
            dur_str = f" ({dur} mos)" if pd.notna(dur) else ""
            desc = str(row.get("description") or "").strip()
            desc_snip = f": {desc[:100]}..." if desc and desc.lower() != "nan" else ""
            career_items.append(f"{title} at {comp}{dur_str}{desc_snip}")

    s_df = dfs.get("skills")
    skills_list = []
    if s_df is not None and not s_df.empty:
        s_matches = s_df[s_df["candidate_id"] == cid]
        for _, row in s_matches.head(8).iterrows():
            name = row.get("name")
            prof_level = row.get("proficiency")
            score_val = row.get("assessment_score")
            score_str = f" [Score: {score_val}]" if pd.notna(score_val) else ""
            if name:
                skills_list.append(f"{name} ({prof_level}{score_str})")

    e_df = dfs.get("education")
    edu_list = []
    if e_df is not None and not e_df.empty:
        e_matches = e_df[e_df["candidate_id"] == cid]
        for _, row in e_matches.iterrows():
            deg = row.get("degree") or ""
            inst = row.get("institution") or ""
            field = row.get("field_of_study") or ""
            tier = row.get("tier") or ""
            edu_str = f"{deg} in {field} from {inst} ({tier})".strip()
            if edu_str:
                edu_list.append(edu_str)

    breakdown = []
    for cat in ["career_history", "skills", "platform_signals", "location", "education", "certification", "language"]:
        if cat in cand_row and pd.notna(cand_row[cat]):
            breakdown.append(f"{cat}: {cand_row[cat]:.3f}")

    summary = (
        f"Candidate ID: {cid} | Rank: {rank} | Final Score: {score:.4f}\n"
        f"Category Scores: {', '.join(breakdown) if breakdown else 'N/A'}\n"
        f"Headline: {prof.get('headline', prof.get('current_title', 'ML Engineer'))}\n"
        f"Current Role: {prof.get('current_title', 'N/A')} at {prof.get('current_company', 'N/A')} "
        f"({prof.get('years_of_experience', 'N/A')} years total exp)\n"
        f"Location: {prof.get('location', 'N/A')} (Relocate: {prof.get('s_willing_to_relocate', 'N/A')}, "
        f"Notice: {prof.get('s_notice_period_days', 'N/A')} days)\n"
        f"Recent Experience:\n  * " + ("\n  * ".join(career_items) if career_items else "Not specified") + "\n"
        f"Key Skills: {', '.join(skills_list) if skills_list else 'Not specified'}\n"
        f"Education: {'; '.join(edu_list) if edu_list else 'Not specified'}"
    )
    return summary


def generate_single_reasoning(
    cand_summary: str,
    rank: int,
    score: float,
    model: str = DEFAULT_MODEL,
    max_retries: int = 2,
) -> str:
    prompt = (
        f"You are an expert talent acquisition and AI engineering recruiter evaluating candidates for "
        f"the Senior AI Engineer (Founding Team) role at Redrob AI.\n"
        f"{JD_CONTEXT}\n\n"
        f"{cand_summary}\n\n"
        f"Instructions: Write a small, concise free-text reasoning (2-3 sentences, 40-70 words) explaining "
        f"specifically why this candidate is placed at Rank {rank} with score {score:.4f}. "
        f"Highlight their key strengths (skills, ranking/retrieval background, experience, location fit) "
        f"or any trade-offs that determine their ranking. Return ONLY the reasoning text."
    )

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.3,
            "num_predict": 100,
        },
    }

    for attempt in range(max_retries + 1):
        try:
            resp = requests.post(OLLAMA_API_URL, json=payload, timeout=45)
            resp.raise_for_status()
            data = resp.json()
            reasoning = data.get("response", "").strip()
            if reasoning:
                return reasoning
        except Exception as e:
            if attempt == max_retries:
                logger.warning("Failed to generate reasoning for rank %s: %s", rank, e)
                return f"Ranked #{rank} based on strong candidate composite score ({score:.4f}) across career history, retrieval/ranking skills, and domain fit."
            time.sleep(1)

    return f"Ranked #{rank} with composite score {score:.4f}."


def explain_top_candidates(
    ranked_df: pd.DataFrame,
    dfs: Dict[str, pd.DataFrame],
    top_k: int = 100,
    model: str = DEFAULT_MODEL,
    max_workers: int = 4,
) -> pd.DataFrame:
    subset = ranked_df.head(top_k).copy().reset_index(drop=True)
    logger.info("[explain] Generating reasoning for top %d candidates using Ollama (%s)", len(subset), model)

    tasks = []
    for idx, row in subset.iterrows():
        cand_summary = build_candidate_summary(row, dfs)
        rank = int(row["rank"])
        score = float(row.get("final_score", row.get("score", 0.0)))
        tasks.append((idx, rank, cand_summary, score))

    reasonings = ["" for _ in range(len(subset))]
    t_start = time.time()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_idx = {
            executor.submit(generate_single_reasoning, summary, rank, score, model): idx
            for idx, rank, summary, score in tasks
        }
        completed = 0
        for future in as_completed(future_to_idx):
            idx = future_to_idx[future]
            try:
                res = future.result()
                reasonings[idx] = res
            except Exception as e:
                logger.error("Error generating reasoning for idx %s: %s", idx, e)
                reasonings[idx] = f"Candidate ranked #{subset.iloc[idx]['rank']} based on composite evaluation."
            completed += 1
            if completed % 10 == 0 or completed == len(subset):
                logger.info("[explain] Progress: %d / %d reasonings generated (%.1fs elapsed)", completed, len(subset), time.time() - t_start)

    subset["reasoning"] = reasonings
    duration = time.time() - t_start
    logger.info("[explain] Completed all %d reasonings in %.2f seconds", len(subset), duration)
    return subset
