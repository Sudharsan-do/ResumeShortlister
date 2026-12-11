import duckdb
import numpy as np
import pandas as pd

from .utils import apply_sql_signals, filter_by_table, minmax, quantile_uniform


def _normalize_grade(grade: str) -> float:
    grade = grade.strip().upper()
    if "CGPA" in grade:
        return float(grade.replace("CGPA", "").strip()) * 10
    return float(grade.replace("%", "").strip())


def score_education(education: pd.DataFrame, part2: dict) -> pd.DataFrame:
    education = education.copy()
    queries = filter_by_table(part2, "education")

    conn = duckdb.connect()
    conn.register("education", education)

    education["score_sql"] = apply_sql_signals(education, queries, conn)
    education["score_norm_sql"] = minmax(education["score_sql"])
    education["tier"] = education["tier"].str.replace("tier_", "").astype("Int8")
    education["grade"] = education["grade"].apply(_normalize_grade)
    education["grade"] = quantile_uniform(education["grade"])

    agg_df = (
        education.groupby("candidate_id", as_index=False)
        .agg(score_sql=("score_norm_sql", "first"))
    )

    relevant_fos = set(part2["relevant_field_of_studies"])
    fos_df = (
        education[education["field_of_study"].isin(relevant_fos)]
        .groupby("candidate_id", as_index=False)
        .agg(
            mean_gpa=("grade", "mean"),
            count_fos=("field_of_study", "count"),
            tier=("tier", "mean"),
        )
    )
    fos_df["score_fos"] = (
        fos_df["mean_gpa"]
        * (1 + 0.2 * np.log1p(fos_df["count_fos"]))
        * (1 + 0.1 * (5 - fos_df["tier"]))
    )

    agg_df = agg_df.merge(fos_df[["candidate_id", "score_fos"]], on="candidate_id", how="left")
    agg_df["score_fos"] = agg_df["score_fos"].fillna(0)

    mask = agg_df["score_fos"] > 0
    agg_df["score_fos_norm"] = 0.0
    if mask.any():
        agg_df.loc[mask, "score_fos_norm"] = quantile_uniform(agg_df.loc[mask, "score_fos"]).to_numpy()

    agg_df["score"] = (
        0.65 * agg_df["score_sql"]
        + 0.25 * agg_df["score_fos_norm"]
        + 0.1 * agg_df["score_sql"] * agg_df["score_fos_norm"]
    )
    agg_df["score"] = minmax(agg_df["score"])

    return agg_df[["candidate_id", "score"]]
