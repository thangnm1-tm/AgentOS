"""W1.5 Store actual pytest phase outcomes, independent of terminal formatting."""

import json
import os
from pathlib import Path

_selected: list[str] = []
_deselected: list[str] = []
_results: dict[str, dict[str, str]] = {}
_blocked: dict[str, str] = {}


def pytest_deselected(items):
    _deselected.extend(item.nodeid for item in items)


def pytest_collection_finish(session):
    _selected.extend(item.nodeid for item in session.items)


def pytest_runtest_logreport(report):
    row = _results.setdefault(report.nodeid, {})
    if report.when in row:
        row["duplicate"] = "error"
    row[report.when] = "xfail" if hasattr(report, "wasxfail") else report.outcome
    if report.skipped:
        for case in ("R02", "T08", "A10"):
            if ("BLOCKED_DATA " + case) in str(report.longrepr):
                _blocked[report.nodeid] = case


def pytest_sessionfinish(session, exitstatus):
    target = Path(os.environ["AGENTOS_INVENTORY"])
    target.write_text(
        json.dumps(
            dict(
                selected=_selected,
                deselected=_deselected,
                results=_results,
                blocked=_blocked,
                exit_code=int(exitstatus),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
