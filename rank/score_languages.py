import pandas as pd

from .utils import minmax

PROFICIENCY_RANK = {"conversational": 0.5, "professional": 0.75, "native": 1.0}


def _build_requirements(part2: dict) -> dict:
    requirements = {}
    for signal in ("must-have", "good-to-have"):
        for group in part2.get(signal, []):
            for language in group["language"]:
                requirements[language] = {
                    "signal": signal,
                    "min_proficiency": group["minimumProficiency"],
                }
    return requirements


def score_languages(languages: pd.DataFrame, part2: dict) -> pd.DataFrame:
    languages = languages.copy()
    requirements = _build_requirements(part2)

    languages["actual_score"] = languages["proficiency"].map(PROFICIENCY_RANK)
    languages["min_score"] = languages["language"].map(
        lambda lang: PROFICIENCY_RANK.get(requirements.get(lang, {}).get("min_proficiency"))
    )
    languages["signal"] = languages["language"].map(lambda lang: requirements.get(lang, {}).get("signal"))
    languages = languages[languages["signal"].notna()].copy()
    languages["lang_score"] = languages["actual_score"].where(
        languages["actual_score"] >= languages["min_score"], 0
    )

    must = languages[languages["signal"] == "must-have"]
    good = languages[languages["signal"] == "good-to-have"]

    must_agg = must.groupby("candidate_id")["lang_score"].mean().rename("must_score")
    good_agg = good.groupby("candidate_id")["lang_score"].mean().rename("good_score")
    must_fail = must.groupby("candidate_id")["lang_score"].min().eq(0).rename("must_fail")

    result = pd.concat([must_agg, good_agg, must_fail], axis=1).reset_index()
    result["must_score"] = result["must_score"].fillna(0)
    result["good_score"] = result["good_score"].fillna(0)
    result["must_fail"] = result["must_fail"].fillna(False).astype(bool)

    result["score"] = (0.7 * result["must_score"] + 0.3 * result["good_score"]).where(~result["must_fail"], 0)
    result = result[["candidate_id", "score"]]

    if not result["score"].empty:
        result["score"] = minmax(result["score"])

    return result
