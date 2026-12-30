"""Read jobs.csv.

A JobError (exit 2) names the line and is one of: a bad amount, an estimate not above its limit,
a duplicate job_id, or a missing column. A short row's missing amount cell is a bad amount, and so
is a row with extra non-blank fields (an amount written with a comma), and so is broken CSV
quoting, which can shift the amounts or swallow later rows. Text fields are taken as written. Amounts are plain dollars (`1250`, `1250.5`, `1250.50`) read as integer cents; commas are
rejected because an unquoted `1,250` splits into two CSV fields.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

COLUMNS = ("job_id", "owner", "vendor", "description", "estimate", "limit")
_AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")


class JobError(ValueError):
    """The input can't be read without guessing."""


@dataclass(frozen=True)
class Job:
    job_id: str
    owner: str
    vendor: str
    description: str
    estimate_cents: int
    limit_cents: int


def parse_cents(value: str, what: str) -> int:
    """'1250', '1250.5' or '1250.50' -> cents; a sign, a comma or a third decimal is an error."""
    text = value.strip()
    if not _AMOUNT.fullmatch(text):
        raise JobError(f"{what} {value!r} is not an amount like 1250 or 1250.00")
    whole, _, frac = text.partition(".")
    return int(whole) * 100 + int(frac.ljust(2, "0") or 0)


def _cell(raw: dict[str | None, object], column: str) -> str:
    """A cell's text; a short row has no cell, which reads as blank (an amount then fails)."""
    value = raw.get(column)
    return value.strip() if isinstance(value, str) else ""


def _check_extras(raw: dict[str | None, object], where: str) -> None:
    """More non-blank fields than the header means an amount was written with a comma."""
    extras = raw.get(None)
    if isinstance(extras, list) and any(str(e).strip() for e in extras):
        raise JobError(f"{where}: bad amount: more fields than the header, so an amount likely "
                       "has a comma (write 1250, not 1,250)")


def _row(raw: dict[str | None, object], where: str) -> Job:
    _check_extras(raw, where)
    job_id = _cell(raw, "job_id")
    estimate = parse_cents(_cell(raw, "estimate"), f"{where}: bad amount: estimate")
    limit = parse_cents(_cell(raw, "limit"), f"{where}: bad amount: limit")
    if estimate <= limit:
        raise JobError(f"{where}: estimate must be above the limit to need approval")
    return Job(job_id, _cell(raw, "owner"), _cell(raw, "vendor"),
               _cell(raw, "description"), estimate, limit)


def _read_rows(text: str) -> tuple[list[str], list[tuple[int, dict[str | None, object]]]]:
    # Strict: a stray or unterminated quote can shift the amounts or swallow the rows after it,
    # so the amounts can't be read without guessing. That is reported as a bad amount.
    reader = csv.DictReader(io.StringIO(text), strict=True)
    rows: list[tuple[int, dict[str | None, object]]] = []
    last_good = 0
    try:
        header = list(reader.fieldnames or [])
        last_good = reader.line_num
        for raw in reader:
            rows.append((reader.line_num, raw))
            last_good = reader.line_num
    except csv.Error as e:
        raise JobError(f"after line {last_good}: bad amount: broken quoting ({e}) means the "
                       "amounts can't be read") from None
    return header, rows


def parse_jobs(text: str) -> list[Job]:
    header, rows = _read_rows(text)
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise JobError(f"missing column(s): {', '.join(missing)}")
    jobs: list[Job] = []
    seen: set[str] = set()
    for line, raw in rows:
        where = f"line {line}"
        job = _row(raw, where)
        if job.job_id in seen:
            raise JobError(f"{where}: duplicate job_id {job.job_id!r}")
        seen.add(job.job_id)
        jobs.append(job)
    return jobs
