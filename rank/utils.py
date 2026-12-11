import re

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler, QuantileTransformer


def minmax(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype=float, index=series.index)
    values = series.to_numpy(dtype=float).reshape(-1, 1)
    scaled = MinMaxScaler().fit_transform(values).ravel()
    return pd.Series(scaled, index=series.index)


def inverse_minmax(series: pd.Series) -> pd.Series:
    return 1 - minmax(series)


def quantile_uniform(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype=float, index=series.index)
    values = series.to_numpy(dtype=float).reshape(-1, 1)
    if values.min() == values.max():
        return pd.Series(np.zeros(len(series)), index=series.index)
    transformed = QuantileTransformer(output_distribution="uniform").fit_transform(values).ravel()
    return pd.Series(transformed, index=series.index)


def clip_quantile(series: pd.Series, q: float = 0.99) -> pd.Series:
    return series.clip(upper=series.quantile(q))


def get_table(sql: str) -> str | None:
    match = re.search(r"\bFROM\s+([a-zA-Z_][a-zA-Z0-9_]*)", sql, re.IGNORECASE)
    return match.group(1) if match else None


def filter_by_table(data: dict, table: str) -> dict:
    sections = ("hard_positive", "soft_positive", "soft_negative", "hard_negative")
    return {
        section: [item for item in data.get(section, []) if get_table(item["sql"]) == table]
        for section in sections
    }


def apply_sql_signals(df: pd.DataFrame, queries: dict, conn) -> pd.Series:
    score = pd.Series(0.0, index=df.index)

    if df.empty:
        return score

    candidate_id = df["candidate_id"]

    for section, items in queries.items():
        for item in items:
            matched = set(conn.execute(item["sql"]).fetchdf()["candidate_id"])
            in_matched = candidate_id.isin(matched)

            if section == "hard_positive":
                score.loc[~in_matched] -= 1
            elif section == "soft_positive":
                score.loc[in_matched] += 0.5
            elif section == "soft_negative":
                score.loc[in_matched] -= 0.5
            elif section == "hard_negative":
                score.loc[in_matched] -= 1

    return score
