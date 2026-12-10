import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "forge_stats", Path(__file__).resolve().parents[1] / "scripts" / "forge_stats.py"
)
fs = importlib.util.module_from_spec(_spec)
sys.modules["forge_stats"] = fs
_spec.loader.exec_module(fs)

NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def pr(ref, created, merged=None, closed=None, state="closed", labels=()):
    return {"head": {"ref": ref}, "created_at": created, "merged_at": merged,
            "closed_at": closed or merged, "state": state,
            "labels": [{"name": n} for n in labels]}


PRS = [
    pr("loop/T4-x", "2026-12-10T01:00:00Z", "2026-12-10T05:00:00Z"),
    pr("scout/2026-12-10", "2026-12-10T06:00:00Z", "2026-12-10T08:00:00Z"),
    pr("loop/T3-y", "2026-12-09T01:00:00Z", state="open", labels=("needs-andrew",)),
    pr("loop/T9-z", "2026-12-09T02:00:00Z", closed="2026-12-09T09:00:00Z"),
    pr("forge/v2", "2026-12-10T10:00:00Z", state="open"),
    pr("loop/T0-old", "2026-11-01T00:00:00Z", "2026-11-01T02:00:00Z"),
]


def test_summary_counts_only_window_and_agent_prs():
    s = fs.summarize(PRS, 7, NOW)
    assert s["opened"] == 4 and s["merged"] == 2
    assert s["merged_build"] == 1 and s["merged_scout"] == 1
    assert s["merge_rate"] == round(2 / 3, 2)
    assert s["median_lead_hours"] == 3.0
    assert s["open"] == 2 and s["needs_andrew"] == 2
    assert s["oldest_open_hours"] == 35.0


def test_empty_is_safe():
    s = fs.summarize([], 7, NOW)
    assert s["merge_rate"] is None and s["median_lead_hours"] is None
    assert "n/a" in fs.render(s)


def test_cli_reads_saved_json(tmp_path, capsys):
    import json
    p = tmp_path / "prs.json"
    p.write_text(json.dumps([PRS[:2], PRS[2:]]))
    assert fs.main(["--json", str(p), "--days", "3650"]) == 0
    assert "merged" in capsys.readouterr().out
