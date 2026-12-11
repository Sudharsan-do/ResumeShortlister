import json
from pathlib import Path

import pandas as pd
from tqdm import tqdm

NESTED_SIGNAL_KEYS = {"skill_assessment_scores", "expected_salary_range_inr_lpa"}


def _parse_record(record, profile_rows, skill_rows, career_rows, cert_rows, edu_rows, lang_rows):
    cid = record.get("candidate_id")

    profile_row = {"candidate_id": cid}
    profile_row.update(record.get("profile", {}))

    signals = record.get("redrob_signals", {})
    for key, value in signals.items():
        if key not in NESTED_SIGNAL_KEYS:
            profile_row[f"s_{key}"] = value

    salary = signals.get("expected_salary_range_inr_lpa") or {}
    profile_row["salary_min_lpa"] = salary.get("min")
    profile_row["salary_max_lpa"] = salary.get("max")

    profile_rows.append(profile_row)

    assessment_scores = signals.get("skill_assessment_scores") or {}
    for skill in record.get("skills") or []:
        row = {"candidate_id": cid}
        row.update(skill)
        row["assessment_score"] = assessment_scores.get(skill.get("name"))
        skill_rows.append(row)

    for job in record.get("career_history") or []:
        row = {"candidate_id": cid}
        row.update(job)
        career_rows.append(row)

    for cert in record.get("certifications") or []:
        row = {"candidate_id": cid}
        row.update(cert)
        cert_rows.append(row)

    for edu in record.get("education") or []:
        row = {"candidate_id": cid}
        row.update(edu)
        edu_rows.append(row)

    for lang in record.get("languages") or []:
        row = {"candidate_id": cid}
        row.update(lang)
        lang_rows.append(row)


def load_all(path: str | Path, chunk_size: int = 10_000, verbose: bool = True) -> dict[str, pd.DataFrame]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if verbose:
        print(f"[load] Reading candidates from {path}")

    profile_rows, skill_rows, career_rows = [], [], []
    cert_rows, edu_rows, lang_rows = [], [], []
    bad_lines = 0

    with path.open("r", encoding="utf-8") as fh:
        candidates = tqdm(fh, desc="Processing candidates", unit="candidate", disable=not verbose)
        for i, raw_line in enumerate(candidates, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                continue

            _parse_record(record, profile_rows, skill_rows, career_rows, cert_rows, edu_rows, lang_rows)

            if verbose and chunk_size and i % chunk_size == 0:
                tqdm.write(f"[load] Parsed {i:,} candidate records")

    if bad_lines and verbose:
        tqdm.write(f"[load] Skipped {bad_lines:,} malformed lines")

    dfs = {
        "profiles": pd.DataFrame(profile_rows),
        "skills": pd.DataFrame(skill_rows),
        "career": pd.DataFrame(career_rows),
        "certifications": pd.DataFrame(cert_rows),
        "education": pd.DataFrame(edu_rows),
        "languages": pd.DataFrame(lang_rows),
    }

    for name, df in dfs.items():
        if "candidate_id" not in df.columns:
            df["candidate_id"] = pd.Series(dtype="object")

    if verbose:
        print(
            "[load] Loaded "
            f"{len(dfs['profiles']):,} profiles, "
            f"{len(dfs['skills']):,} skills, "
            f"{len(dfs['career']):,} career records"
        )

    return dfs


def filter_open_to_work(dfs: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    profiles = dfs["profiles"]
    open_flag_col = "s_open_to_work_flag" if "s_open_to_work_flag" in profiles.columns else "open_to_work_flag"
    open_ids = set(profiles.loc[profiles[open_flag_col].astype(bool), "candidate_id"])

    print(f"[filter] Retaining {len(open_ids):,} open-to-work candidates")

    return {
        name: df[df["candidate_id"].isin(open_ids)].reset_index(drop=True)
        for name, df in dfs.items()
    }
