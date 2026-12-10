"""Forge throughput and quality stats from GitHub's pull-request list.

Usage:
    python scripts/forge_stats.py --days 7                 # fetch with gh api (both repos)
    python scripts/forge_stats.py --json prs.json --days 7 # offline, from saved API output
Prints one short summary block for the Forge report's Health section.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone

REPOS = ("andrewpalbers-sudo/doc-assistant", "andrewpalbers-sudo/forge-lab")


def _ts(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def kind(pr: dict) -> str:
    ref = pr.get("head", {}).get("ref", "")
    return ref.split("/", 1)[0] if "/" in ref else "other"


def summarize(prs: list[dict], days: int, now: datetime) -> dict:
    since = now - timedelta(days=days)
    agent = [p for p in prs if kind(p) in ("loop", "scout")]
    opened = [p for p in agent if _ts(p["created_at"]) >= since]
    merged = [p for p in agent if p.get("merged_at") and _ts(p["merged_at"]) >= since]
    lead = [(_ts(p["merged_at"]) - _ts(p["created_at"])).total_seconds() / 3600 for p in merged]
    open_now = [p for p in prs if p.get("state") == "open"]
    labels = lambda p: {l["name"] for l in p.get("labels", [])}  # noqa: E731
    needs = [p for p in open_now if "needs-andrew" in labels(p) or kind(p) in ("proposal", "forge")]
    oldest = max(((now - _ts(p["created_at"])).total_seconds() / 3600 for p in open_now), default=0.0)
    closed_agent = [p for p in agent if p.get("closed_at") and _ts(p["closed_at"]) >= since]
    return {
        "days": days,
        "opened": len(opened),
        "merged": len(merged),
        "merged_build": sum(kind(p) == "loop" for p in merged),
        "merged_scout": sum(kind(p) == "scout" for p in merged),
        "merge_rate": round(len(merged) / len(closed_agent), 2) if closed_agent else None,
        "median_lead_hours": round(statistics.median(lead), 1) if lead else None,
        "open": len(open_now),
        "needs_andrew": len(needs),
        "oldest_open_hours": round(oldest, 1),
    }


def render(s: dict) -> str:
    rate = "n/a" if s["merge_rate"] is None else f"{s['merge_rate']:.0%}"
    lead = "n/a" if s["median_lead_hours"] is None else f"{s['median_lead_hours']}h"
    return (
        f"Forge, last {s['days']} days: {s['merged']} merged ({s['merged_build']} build, "
        f"{s['merged_scout']} scout) of {s['opened']} opened; merge rate {rate}; "
        f"median PR-to-merge {lead}. Open now: {s['open']} ({s['needs_andrew']} need Andrew); "
        f"oldest open {s['oldest_open_hours']}h."
    )


def fetch() -> list[dict]:
    out: list[dict] = []
    for repo in REPOS:
        raw = subprocess.run(
            ["gh", "api", "--paginate", "--slurp", f"repos/{repo}/pulls?state=all&per_page=100"],
            check=True, capture_output=True, text=True,
        ).stdout
        pages = json.loads(raw)
        out.extend(p for page in pages for p in page)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="saved pulls API output (a list, or a list of lists)")
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args(argv)
    if args.json:
        with open(args.json) as fh:
            data = json.load(fh)
        prs = [p for x in data for p in (x if isinstance(x, list) else [x])]
    else:
        prs = fetch()
    print(render(summarize(prs, args.days, datetime.now(timezone.utc))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
