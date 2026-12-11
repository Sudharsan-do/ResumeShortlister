import pandas as pd

CATEGORY_TO_LABEL = {
    "skills": "skills",
    "location": "location",
    "certification": "certifications",
    "education": "education",
    "career_history": "career",
    "language": "languages",
    "platform_signals": "platform",
}


def aggregate_scores(category_scores: dict[str, pd.DataFrame], weights: dict[str, float]) -> pd.DataFrame:
    merged = None

    for category, weight in weights.items():
        label = CATEGORY_TO_LABEL[category]
        df = category_scores[label][["candidate_id", "score"]].rename(columns={"score": category})
        merged = df if merged is None else merged.merge(df, on="candidate_id", how="outer")

    weight_cols = list(weights.keys())
    merged[weight_cols] = merged[weight_cols].fillna(0)

    merged["final_score"] = sum(merged[category] * weight for category, weight in weights.items())
    merged = merged.sort_values(["final_score", "candidate_id"], ascending=[False, True]).reset_index(drop=True)
    merged.insert(0, "rank", merged.index + 1)

    return merged
