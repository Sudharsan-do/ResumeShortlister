import duckdb
import pandas as pd

from .utils import apply_sql_signals, filter_by_table, minmax


def score_certifications(certifications: pd.DataFrame, part1: dict) -> pd.DataFrame:
    certifications = certifications.copy()
    queries = filter_by_table(part1, "certifications")

    conn = duckdb.connect()
    conn.register("certifications", certifications)

    certifications["score_sql"] = apply_sql_signals(certifications, queries, conn)
    certifications["score"] = minmax(certifications["score_sql"])

    return (
        certifications.groupby("candidate_id", as_index=False)
        .agg(score=("score", "first"))
    )
