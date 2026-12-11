import numpy as np
import pandas as pd
from scipy.stats import norm

from .utils import minmax

PROFICIENCY_WEIGHTS = {"beginner": 0.25, "intermediate": 0.50, "advanced": 0.75, "expert": 1.00}
TIER_WEIGHTS = {"musthave": 0.6, "goodtohave": 0.3, "nicetohave": 0.1}


def _cluster_score(candidate_skills: dict, cluster_skills: list, alpha: float = 0.5) -> float:
    matched = sorted((candidate_skills[s] for s in cluster_skills if s in candidate_skills), reverse=True)
    return sum(score * (alpha**i) for i, score in enumerate(matched))


def _candidate_score(candidate_skills: dict, jd_clusters: dict, alpha: float = 0.5) -> float:
    score = 0.0
    for tier, weight in TIER_WEIGHTS.items():
        tier_score = sum(
            _cluster_score(candidate_skills, cluster, alpha) for cluster in jd_clusters[tier].values()
        )
        score += weight * tier_score
    return score


def score_skills(skills: pd.DataFrame, part5: dict, part6: dict) -> pd.DataFrame:
    skills = skills.copy()

    score = skills["assessment_score"]
    z = (score - score.mean()) / score.std()
    skills["assessment_score_norm"] = pd.Series(norm.cdf(z), index=skills.index).fillna(0.5)

    skills["proficiency_norm"] = skills["proficiency"].map(PROFICIENCY_WEIGHTS)

    cap_endorsements = skills["endorsements"].quantile(0.99)
    cap_duration = skills["duration_months"].quantile(0.99)
    skills["endorsements_norm"] = np.log1p(skills["endorsements"].clip(upper=cap_endorsements)) / np.log1p(
        cap_endorsements
    )
    skills["duration_months_norm"] = np.log1p(skills["duration_months"].clip(upper=cap_duration)) / np.log1p(
        cap_duration
    )

    feature_cols = ["proficiency_norm", "duration_months_norm", "endorsements_norm", "assessment_score_norm"]
    features = np.clip(skills[feature_cols].to_numpy(), 1e-6, 1.0)

    weights = part5["skills"]
    w = np.array([weights["proficiency"], weights["duration"], weights["endorsements"], weights["assessment"]])
    skills["skill_score"] = features @ w

    jd_clusters = part6["skills"]
    candidate_skill_dicts = skills.groupby("candidate_id").apply(
        lambda g: dict(zip(g["name"], g["skill_score"]))
    )

    agg_df = (
        candidate_skill_dicts.apply(_candidate_score, jd_clusters=jd_clusters, alpha=0.5)
        .rename("agg_skill_score")
        .reset_index()
    )

    agg_df["score"] = minmax(agg_df["agg_skill_score"])
    return agg_df[["candidate_id", "score"]]
