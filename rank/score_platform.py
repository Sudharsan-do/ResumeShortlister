import numpy as np
import pandas as pd

from .utils import clip_quantile, inverse_minmax, minmax

KNOCKBACK_CONST = 0.1

BOOL_COLS = ["verified_email", "verified_phone", "linkedin_connected"]
REGULAR_COLS = ["applications_submitted_30d", "salary_min_lpa"]
CLIPPED_COLS = [
    "profile_views_received_30d",
    "connection_count",
    "search_appearance_30d",
    "saved_by_recruiters_30d",
]
BOUNDED_COLS = ["recruiter_response_rate", "interview_completion_rate"]
INVERSE_COLS = ["avg_response_time_hours", "notice_period_days"]
SENTINEL_COLS = ["github_activity_score", "offer_acceptance_rate"]

DROP_PROFILE_COLS = [
    "anonymized_name",
    "headline",
    "summary",
    "location",
    "country",
    "years_of_experience",
    "current_title",
    "current_company",
    "current_company_size",
    "current_industry",
    "endorsements_received",
    "preferred_work_mode",
    "willing_to_relocate",
    "open_to_work_flag",
]


def _gate_transform(values: pd.Series, gate: dict) -> np.ndarray:
    arr = values.to_numpy(dtype=float)

    if "max" in gate:
        g = gate["max"]
        k = -np.log(KNOCKBACK_CONST) / g
        return np.where(arr <= g, 1.0, np.exp(-k * (arr - g)))

    if "min" in gate:
        g = gate["min"]
        k = -np.log(KNOCKBACK_CONST) / g
        return np.where(arr >= g, 1.0, np.exp(-k * (g - arr)))

    return arr


def score_platform_signals(profiles: pd.DataFrame, part4: dict) -> pd.DataFrame:
    dfp = profiles.copy()
    dfp.columns = [c[2:] if c.startswith("s_") else c for c in dfp.columns]
    dfp.drop(columns=[c for c in DROP_PROFILE_COLS if c in dfp.columns], inplace=True)

    today = pd.Timestamp.now().normalize()
    dfp["last_active_date"] = pd.to_datetime(dfp["last_active_date"])
    dfp["signup_date"] = pd.to_datetime(dfp["signup_date"])
    dfp["days_since_last_active"] = (today - dfp["last_active_date"]).dt.days
    dfp["days_since_signup"] = (today - dfp["signup_date"]).dt.days
    dfp.drop(columns=["salary_max_lpa", "signup_date", "last_active_date"], inplace=True)

    gates = {s["field"]: s["hard_gate"] for s in part4["signals"] if "hard_gate" in s}

    col = "profile_completeness_score"
    dfp[col] = _gate_transform(dfp[col], gates[col]) if col in gates else minmax(dfp[col])

    gate_name = "no_of_days_since_signup"
    dfp["days_since_signup"] = (
        _gate_transform(dfp["days_since_signup"], gates[gate_name])
        if gate_name in gates
        else minmax(dfp["days_since_signup"])
    )

    gate_name = "no_of_days_since_lastactive"
    dfp["days_since_last_active"] = (
        _gate_transform(dfp["days_since_last_active"], gates[gate_name])
        if gate_name in gates
        else inverse_minmax(dfp["days_since_last_active"])
    )

    for col in BOOL_COLS:
        dfp[col] = dfp[col].astype(float)

    for col in REGULAR_COLS:
        if col in gates:
            dfp[col] = _gate_transform(dfp[col], gates[col])
        else:
            dfp[col] = (1 - dfp[col].rank(pct=True)) if col == "salary_min_lpa" else minmax(dfp[col])

    for col in CLIPPED_COLS:
        dfp[col] = _gate_transform(dfp[col], gates[col]) if col in gates else dfp[col].rank(pct=True)

    for col in BOUNDED_COLS:
        dfp[col] = _gate_transform(dfp[col], gates[col]) if col in gates else dfp[col].clip(0, 1)

    for col in INVERSE_COLS:
        if col in gates:
            dfp[col] = _gate_transform(dfp[col], gates[col])
        else:
            series = clip_quantile(dfp[col]) if col == "avg_response_time_hours" else dfp[col]
            dfp[col] = inverse_minmax(series)

    for col in SENTINEL_COLS:
        mask = dfp[col] != -1
        if col in gates:
            dfp.loc[mask, col] = _gate_transform(dfp.loc[mask, col], gates[col])
        else:
            dfp.loc[mask, col] = minmax(dfp.loc[mask, col])
        dfp.loc[~mask, col] = np.nan

    weights = part4["weights"]
    cont_cols = [k for k in weights if k not in BOOL_COLS]

    cont_weight_vals = pd.Series({k: weights[k] for k in cont_cols})
    bool_weight_vals = pd.Series({k: weights[k] for k in BOOL_COLS})

    cont_signals = dfp[cont_cols]
    eps = 0.01
    log_signals = np.log(cont_signals.clip(lower=eps))
    cont_row_weight_sum = cont_signals.notna().mul(cont_weight_vals, axis=1).sum(axis=1)
    weighted_log_sum = (log_signals * cont_weight_vals).sum(axis=1, skipna=True)
    geo_score = np.exp(weighted_log_sum / cont_row_weight_sum)

    bool_signals = dfp[BOOL_COLS]
    bool_row_weight_sum = bool_signals.notna().mul(bool_weight_vals, axis=1).sum(axis=1)
    bool_score = (bool_signals * bool_weight_vals).sum(axis=1, skipna=True) / bool_row_weight_sum

    total_cont_weight = cont_weight_vals.sum()
    total_bool_weight = bool_weight_vals.sum()
    dfp["score"] = (geo_score * total_cont_weight + bool_score * total_bool_weight) / (
        total_cont_weight + total_bool_weight
    )

    return dfp[["candidate_id", "score"]]
