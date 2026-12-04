"""Fetch, validate and save the dashboard snapshot for a Git deployment."""
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
import json
import math
import os
import tempfile

from data_sources import BUNDLED_CACHE_PATH, JST, fetch_all


def series_dates(rows):
    result = defaultdict(set)
    for row in rows:
        key = (row["category"], row["series"])
        day = date.fromisoformat(row["date"])
        if day in result[key] or not isinstance(row["value"], (int, float)) or not math.isfinite(row["value"]):
            raise ValueError(f"Duplicate or invalid observation: {key} {day}")
        result[key].add(day)
    return result


def save_json(path, payload):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as pending:
        tmp = Path(pending.name)
        try:
            json.dump(payload, pending, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            pending.write("\n")
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def refresh():
    old = json.loads(BUNDLED_CACHE_PATH.read_text(encoding="utf-8"))
    new = fetch_all()
    new.pop("data_dir", None)
    previous = series_dates(old["rows"])
    observed = series_dates(new["rows"])
    if not previous or not previous.keys() <= observed.keys():
        raise ValueError("Published series are missing from the new snapshot")
    if any(max(observed[key]) < max(previous[key]) for key in previous):
        raise ValueError("A published series regressed")
    latest = max(max(days) for days in observed.values())
    if latest > datetime.now(JST).date():
        raise ValueError("The snapshot contains a future observation date")
    if not new["technical"] or new["technical"][-1]["date"] < old["technical"][-1]["date"]:
        raise ValueError("The technical series is missing or regressed")
    status = BUNDLED_CACHE_PATH.with_name("cache-status.json")
    if status.exists() and new["rows"] == old["rows"] and new["technical"] == old["technical"]:
        print("No changed observations; preserving the published snapshot.")
        return
    summary = {"fetched_at": new["fetched_at"], "latest_date": latest.isoformat(),
               "rows": len(new["rows"]), "series": len(observed), "fingerprint": new["fingerprint"]}
    save_json(BUNDLED_CACHE_PATH, new)
    save_json(status, summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    refresh()
