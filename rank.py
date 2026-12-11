import argparse
import json
import logging
import time
from pathlib import Path

from rank.aggregate import aggregate_scores
from rank.explain import explain_top_candidates
from rank.loader import filter_open_to_work, load_all
from rank.score_career import score_career_history
from rank.score_certifications import score_certifications
from rank.score_education import score_education
from rank.score_languages import score_languages
from rank.score_location import score_location
from rank.score_platform import score_platform_signals
from rank.score_skills import score_skills

DEFAULT_WEIGHTS = {
    "skills": 0.35,
    "location": 0.12,
    "certification": 0.02,
    "education": 0.05,
    "career_history": 0.36,
    "language": 0.01,
    "platform_signals": 0.09,
}

logger = logging.getLogger(__name__)


def load_json(path: str) -> dict:
    logger.info("Loading JSON signal file: %s", path)
    with open(path) as f:
        result = json.load(f)
    logger.info("Loaded JSON signal file: %s", path)
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rank candidates against a job description.")
    parser.add_argument("--candidates", required=True, help="Path to candidates.jsonl")
    parser.add_argument("--out", required=True, help="Path to write the submission CSV")
    parser.add_argument("--llmout", default="llmout", help="Directory containing part1-part6 JD signal files")
    parser.add_argument("--weights", default=None, help="Optional path to a JSON file of category weights")
    parser.add_argument("--top-k", type=int, default=100, help="Number of top candidates to keep in submission")
    parser.add_argument("--explain", action="store_true", default=True, help="Generate free-text reasoning using Ollama")
    parser.add_argument("--no-explain", dest="explain", action="store_false", help="Disable Ollama reasoning generation")
    parser.add_argument("--model", default="qwen2.5:3b", help="Ollama LLM model to use for reasoning")
    parser.add_argument("--workers", type=int, default=4, help="Number of worker threads for parallel LLM generation")
    parser.add_argument("--reasoning-out", default=None, help="Optional path to save CSV/JSON with reasoning")
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for noisy_logger in (
        "httpx",
        "httpx2",
        "httpcore",
        "huggingface_hub",
        "sentence_transformers",
        "transformers",
    ):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)
    args = parse_args()
    llmout = Path(args.llmout)

    total_start_time = time.time()
    logger.info("[start] Candidate ranking pipeline")
    logger.info("[config] candidates=%s", args.candidates)
    logger.info("[config] output=%s, top_k=%s, llmout=%s", args.out, args.top_k, llmout)
    logger.info("[config] explain=%s, model=%s, workers=%s", args.explain, args.model, args.workers)

    weights = load_json(args.weights) if args.weights else DEFAULT_WEIGHTS
    logger.info("[config] Using %s weights", "custom" if args.weights else "default")

    part1 = load_json(llmout / "part1.json")
    part2 = load_json(llmout / "part2.json")
    part4 = load_json(llmout / "part4.json")
    part5 = load_json(llmout / "part5.json")
    part6 = load_json(llmout / "part6.json")

    t_load_start = time.time()
    logger.info("[stage] Loading candidate records")
    dfs = load_all(args.candidates)
    logger.info("[stage] Filtering candidates")
    dfs = filter_open_to_work(dfs)
    load_duration = time.time() - t_load_start
    logger.info("[stage] Data loading and filtering completed in %.2f seconds", load_duration)

    scoring_steps = [
        ("career", lambda: score_career_history(dfs["career"], part1)),
        ("certifications", lambda: score_certifications(dfs["certifications"], part1)),
        ("education", lambda: score_education(dfs["education"], part2)),
        ("location", lambda: score_location(dfs["profiles"], part2)),
        ("languages", lambda: score_languages(dfs["languages"], part2)),
        ("skills", lambda: score_skills(dfs["skills"], part5, part6)),
        ("platform", lambda: score_platform_signals(dfs["profiles"], part4)),
    ]
    category_scores = {}
    scoring_times = {}

    for category, score_fn in scoring_steps:
        logger.info("[score] Calculating %s scores", category)
        t_step_start = time.time()
        category_scores[category] = score_fn()
        step_duration = time.time() - t_step_start
        scoring_times[category] = step_duration
        logger.info("[score] Completed %s scores in %.2f seconds", category, step_duration)

    career_scoring_time = scoring_times.get("career", 0.0)

    t_agg_start = time.time()
    logger.info("[stage] Aggregating category scores")
    ranked = aggregate_scores(category_scores, weights)
    agg_duration = time.time() - t_agg_start
    logger.info("[stage] Ranked %s candidates in %.2f seconds", len(ranked), agg_duration)

    top_k = args.top_k
    if len(ranked) < top_k:
        raise ValueError(f"Only {len(ranked)} candidates available after filtering; cannot create top-{top_k} submission")

    submission = ranked.head(top_k).copy()
    submission_out = submission[["candidate_id", "rank", "final_score"]].rename(columns={"final_score": "score"})

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("[stage] Writing submission to %s", out_path)
    submission_out.to_csv(out_path, index=False)
    logger.info("[done] Wrote top-%s submission (%s rows) -> %s", top_k, len(submission_out), out_path)

    llm_reasoning_duration = 0.0
    explained_df = None
    if args.explain:
        logger.info("[stage] Generating LLM reasoning for top-%s candidates using model=%s", top_k, args.model)
        t_llm_start = time.time()
        explained_df = explain_top_candidates(
            ranked,
            dfs,
            top_k=top_k,
            model=args.model,
            max_workers=args.workers,
        )
        llm_reasoning_duration = time.time() - t_llm_start

        reasoning_csv = (
            Path(args.reasoning_out)
            if args.reasoning_out
            else out_path.with_name(f"{out_path.stem}_with_reasoning.csv")
        )
        explained_df.to_csv(reasoning_csv, index=False)
        logger.info("[done] Saved detailed candidates with reasoning -> %s", reasoning_csv)

        reasoning_json = out_path.with_name("top_100_reasoning.json")
        reasoning_records = explained_df[["rank", "candidate_id", "final_score", "reasoning"]].to_dict(orient="records")
        with open(reasoning_json, "w") as f:
            json.dump(reasoning_records, f, indent=2)
        logger.info("[done] Saved reasoning JSON -> %s", reasoning_json)

    total_duration = time.time() - total_start_time

    # Print clean timing summary and insights
    print("\n" + "=" * 70)
    print("                      EXECUTION & TIMING SUMMARY")
    print("=" * 70)
    print(f"Data Loading & Filtering Time : {load_duration:.2f} seconds")
    print("-" * 70)
    print("Scoring Breakdown:")
    for cat, dur in scoring_times.items():
        highlight = " <-- [REQUESTED METRIC]" if cat == "career" else ""
        print(f"  - {cat:<18}: {dur:6.2f} seconds{highlight}")
    print("-" * 70)
    print(f"CAREER_HISTORY SCORING TIME   : {career_scoring_time:.2f} seconds")
    if args.explain:
        print(f"LLM REASONING GENERATION TIME : {llm_reasoning_duration:.2f} seconds ({top_k} candidates)")
    print(f"TOTAL PIPELINE EXECUTION TIME : {total_duration:.2f} seconds")
    print("=" * 70 + "\n")

    if explained_df is not None:
        print("SAMPLE TOP 5 CANDIDATES WITH REASONING:")
        print("-" * 70)
        for _, r in explained_df.head(5).iterrows():
            print(f"Rank {int(r['rank'])} | {r['candidate_id']} | Score: {r['final_score']:.4f}")
            print(f"Reasoning: {r['reasoning']}\n")
        print("-" * 70)


if __name__ == "__main__":
    main()

