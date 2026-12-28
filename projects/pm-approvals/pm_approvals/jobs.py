"""Read jobs.csv, strictly.

Anything that can't be read without guessing is a JobError naming the line, never a default.
Amounts are plain dollars (`1250`, `1250.5`, `1250.50`) read as integer cents; commas are
rejected because an unquoted `1,250` splits into two CSV fields.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

COLUMNS = ("job_id", "owner", "vendor", "description", "estimate", "limit")
_AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")
_JOB_ID = re.compile(r"[A-Za-z0-9_-]+")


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


def _text(raw: dict[str, str], column: str, where: str) -> str:
    value = raw[column].strip()
    if not value:
        raise JobError(f"{where}: {column} must not be blank")
    if "\n" in value or "\r" in value:
        raise JobError(f"{where}: {column} must be one line")
    return value


def _row(raw: dict[str, str], where: str) -> Job:
    job_id = _text(raw, "job_id", where)
    if not _JOB_ID.fullmatch(job_id):
        raise JobError(f"{where}: job_id {job_id!r} may hold only letters, digits, '-' and '_'")
    estimate = parse_cents(raw["estimate"], f"{where}: estimate")
    limit = parse_cents(raw["limit"], f"{where}: limit")
    if estimate <= limit:
        raise JobError(f"{where}: estimate must be above the limit to need approval")
    return Job(job_id, _text(raw, "owner", where), _text(raw, "vendor", where),
               _text(raw, "description", where), estimate, limit)


def _read_rows(text: str) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    reader = csv.DictReader(io.StringIO(text), strict=True)
    try:
        header = list(reader.fieldnames or [])
        rows = [(reader.line_num, raw) for raw in reader]
    except csv.Error as e:
        raise JobError(f"not a readable CSV: {e}") from None
    return header, rows


def parse_jobs(text: str) -> list[Job]:
    header, rows = _read_rows(text)
    if len(header) != len(set(header)):
        raise JobError("duplicate column in header")
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise JobError(f"missing column(s): {', '.join(missing)}")
    jobs: list[Job] = []
    seen: set[str] = set()
    for line, raw in rows:
        where = f"line {line}"
        if None in raw:
            raise JobError(f"{where}: more fields than the header; amounts take no commas")
        if any(raw.get(c) is None for c in COLUMNS):
            raise JobError(f"{where}: too few fields")
        job = _row(raw, where)
        if job.job_id in seen:
            raise JobError(f"{where}: duplicate job_id {job.job_id!r}")
        seen.add(job.job_id)
        jobs.append(job)
    return jobs
