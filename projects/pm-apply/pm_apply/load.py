"""Read applications.csv strictly; any bad input raises InputError (exit 2).

A blank field is not bad input: it makes the application INCOMPLETE (see check.py). Bad input is
a wrong header, a row with the wrong field count, a blank or duplicate app_id, a non-blank amount
that is not dollars with at most two decimals, a rent of zero, or a yes/no field with another value.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

COLUMNS = ("app_id", "monthly_income", "rent", "id_provided", "signed")
AMOUNT = re.compile(r"([0-9]{1,12})(?:\.([0-9]{1,2}))?")  # ASCII digits only
RATIO = re.compile(r"[0-9]{1,6}(?:\.[0-9]{1,6})?")
YES_NO = ("yes", "no")


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Application:
    app_id: str
    monthly_income: int | None  # cents; None when blank
    rent: int | None  # cents; None when blank
    id_provided: str | None  # "yes" / "no"; None when blank
    signed: str | None


def parse_cents(text: str, where: str) -> int:
    match = AMOUNT.fullmatch(text)
    if match is None:
        raise InputError(f"{where}: bad amount {text!r}: dollars with at most two decimals, no $ or commas")
    return int(match.group(1)) * 100 + int((match.group(2) or "").ljust(2, "0"))


def parse_ratio(text: str) -> Fraction:
    """A minimum income/rent ratio above zero, read exactly (`3`, `2.5`); anything else is bad input."""
    if RATIO.fullmatch(text) is None:
        raise InputError(f"--min-ratio {text!r}: must be a number above zero such as 3 or 2.5")
    value = Fraction(text)
    if value <= 0:
        raise InputError(f"--min-ratio {text!r}: must be above zero")
    return value


def _yes_no(text: str, where: str) -> str:
    if text not in YES_NO:
        raise InputError(f"{where}: must be yes or no, got {text!r}")
    return text


def _check_header(header: list[str]) -> None:
    dupes = sorted({c for c in header if header.count(c) > 1})
    missing = [c for c in COLUMNS if c not in header]
    extra = [c for c in header if c not in COLUMNS]
    problems = [f"{label}: {', '.join(c or repr(c) for c in cols)}" for label, cols in
                (("duplicate column", dupes), ("missing column", missing), ("extra column", extra)) if cols]
    if problems:
        raise InputError("header " + "; ".join(problems) + f" (expected exactly {','.join(COLUMNS)})")


def _to_application(fields: dict[str, str], line: int) -> Application:
    where = f"line {line}"
    app_id = fields["app_id"]
    if not app_id:
        raise InputError(f"{where}: empty app_id")
    income, rent, id_provided, signed = (fields[c] or None for c in COLUMNS[1:])
    rent_cents = parse_cents(rent, f"{where} rent") if rent else None
    if rent_cents == 0:
        raise InputError(f"{where}: rent must be above zero")
    return Application(
        app_id=app_id,
        monthly_income=parse_cents(income, f"{where} monthly_income") if income else None,
        rent=rent_cents,
        id_provided=_yes_no(id_provided, f"{where} id_provided") if id_provided else None,
        signed=_yes_no(signed, f"{where} signed") if signed else None,
    )


def read_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    """Return (line number, stripped fields) per non-empty row, after checking header and field counts."""
    rows: list[tuple[int, dict[str, str]]] = []
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, strict=True)
            header = next(reader, None)
            if header is None:
                raise InputError(f"{path.name}: empty file, no header")
            header = [h.strip() for h in header]
            _check_header(header)
            for raw in reader:
                if not raw:  # a blank line
                    continue
                if len(raw) != len(header):
                    raise InputError(f"{path.name} line {reader.line_num}: {len(raw)} fields, expected "
                                     f"{len(header)} (amounts take no commas; quote text with commas)")
                rows.append((reader.line_num, {h: v.strip() for h, v in zip(header, raw)}))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    return rows


def load_applications(path: Path) -> list[Application]:
    apps: list[Application] = []
    seen: set[str] = set()
    for line, fields in read_rows(path):
        app = _to_application(fields, line)
        if app.app_id in seen:
            raise InputError(f"{path.name} line {line}: duplicate app_id {app.app_id!r}")
        seen.add(app.app_id)
        apps.append(app)
    return apps
