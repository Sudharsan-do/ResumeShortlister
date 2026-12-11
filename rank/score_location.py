import duckdb
import pandas as pd

from .utils import apply_sql_signals, filter_by_table, minmax

LOCATION_COLUMNS = ["candidate_id", "location", "country", "s_willing_to_relocate", "s_preferred_work_mode"]
RENAME_MAP = {"s_willing_to_relocate": "willing_to_relocate", "s_preferred_work_mode": "preferred_work_mode"}


def score_location(profiles: pd.DataFrame, part2: dict) -> pd.DataFrame:
    location = profiles[LOCATION_COLUMNS].rename(columns=RENAME_MAP).copy()
    queries = filter_by_table(part2, "location")

    conn = duckdb.connect()
    conn.register("location", location)

    location["score_sql"] = apply_sql_signals(location, queries, conn)
    location["score"] = minmax(location["score_sql"])

    return location[["candidate_id", "score"]]
