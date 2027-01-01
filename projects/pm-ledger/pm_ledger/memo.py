"""Find which units a deposit memo names, and say when a mention can't be trusted.

Every place a unit's name appears as a whole token is a mention. The longest unit wins ("10-A" beats
"10"). Full dates and "$" amounts are ignored. What is left is one of:
- clear: the unit stands alone, sits in a list ("5A/5B", "2,4") or follows a word like RENT or UNIT;
- noise: it may be part of a short date, time, amount or reference ("11/2", "NOV 2", "CHECK 101");
- partial: it is joined to something unknown and may be another unit ("10-B" when only 10 is charged),
  or it is a bare number with nothing saying it is a unit ("UNIT 4 SMITH 2").
A number is a unit only after a word like UNIT or RENT, after "#", at the start of the memo, or in a list
with a clear unit ("2, 4 AND 11"). Once a singular label names a unit, RENT is no longer enough.
Noise is ignored when a clear mention follows a singular label ("UNIT 4 11/2" is unit 4) or when it
only repeats units already clear. Any other noise or partial mention makes the whole memo ambiguous."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

_LABELS = frozenset("UNIT APT APARTMENT SUITE STE ROOM RM".split())
_MONTHS = frozenset("JAN FEB MAR APR MAY JUN JUL AUG SEP SEPT OCT NOV DEC JANUARY FEBRUARY MARCH APRIL JUNE JULY "
                    "AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER".split())
_FILLER = _LABELS | _MONTHS | frozenset("UNITS APTS SUITES ROOMS RENT PAYMENT PMT PAID ACH ZELLE VENMO FOR".split())
_BEFORE_A_NUMBER = _FILLER - {"PAID", "ACH", "ZELLE", "VENMO"}  # "ACH 11" is more likely a reference than unit 11
_REFERENCES = frozenset("CHECK CHK CK CHEQUE REF REFERENCE INV INVOICE CONF CONFIRMATION TXN TRN TRANSACTION TRACE "
                        "ID ACCT ACCOUNT PART PARTIAL INSTALLMENT WEEK WK DAY OF DUE".split())

_COUNTED = frozenset("OF MONTH MONTHS WEEK WEEKS DAY DAYS TENANT TENANTS PEOPLE PERSONS PAYMENTS CHECKS".split())

_AN = r"[^\W_]"  # any letter or digit
_START, _END = rf"(?<!{_AN})(?<!{_AN}[/.,:-])", rf"(?!{_AN})(?![/.,:-]{_AN})"
_IGNORED = re.compile(
    rf"{_START}(?:[0-9]{{4}}[/.-][0-9]{{1,2}}[/.-][0-9]{{1,2}}|[0-9]{{1,2}}[/.-][0-9]{{1,2}}[/.-][0-9]{{4}}){_END}"
    rf"|\$ ?[0-9]+(?:,[0-9]{{3}})*(?:\.[0-9]{{2}})?{_END}")
_NOISE = re.compile(
    rf"{_START}(?:[0-9]{{1,2}}[/.-][0-9]{{1,2}}(?:[/.-][0-9]{{2}})?"  # 11/2, 11-02-26
    rf"|[0-9]{{1,2}}:[0-9]{{2}}(?::[0-9]{{2}})?"  # 11:30
    rf"|[0-9]+\.[0-9]{{2}}|[0-9]{{1,3}}(?:,[0-9]{{3}})+(?:\.[0-9]{{2}})?){_END}")  # 450.00, 1,450
_CONTEXT = 40  # characters of memo looked at on each side of a mention

Span = tuple[int, int]


@dataclass(frozen=True)
class MemoUnits:
    """Units to pay (`named`), or the candidates a person must choose from (`ambiguous`). Never both."""
    named: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Mention:
    unit: str
    span: Span
    kind: str  # clear, noise or partial
    labelled: bool


@dataclass(frozen=True)
class _Memo:
    text: str
    spans: dict[Span, str]  # where each unit is mentioned
    starts: dict[int, str]
    ends: dict[int, str]
    noise: dict[int, Span]  # each character of a noise region, to that region


def _regions(rx: re.Pattern[str], text: str) -> dict[int, Span]:
    return {i: m.span() for m in rx.finditer(text) for i in range(*m.span())}


def _region_around(span: Span, regions: dict[int, Span]) -> Span | None:
    region = regions.get(span[0])
    return region if region and span[1] <= region[1] else None


def _spans(memo: str, units: Iterable[str]) -> dict[Span, str]:
    """Whole-token mentions, without those inside a longer unit's mention or an ignored date or amount."""
    found = {m.span(): u for u in units for m in re.finditer(rf"(?<!{_AN}){re.escape(u)}(?!{_AN})", memo, re.I)}
    ignored = _regions(_IGNORED, memo)
    kept, reach = {}, 0
    for s in sorted(found, key=lambda s: (s[0], -s[1])):
        if s[1] > reach and not _region_around(s, ignored):
            kept[s] = found[s]
        reach = max(reach, s[1])
    return kept


def _scan(text: str, units: Iterable[str]) -> _Memo:
    spans = _spans(text, units)
    return _Memo(text, spans, {s: u for (s, _), u in spans.items()}, {e: u for (_, e), u in spans.items()}, _regions(_NOISE, text))


def _joined_to_unknown(memo: _Memo, span: Span, before: str, after: str) -> bool:
    """True when the mention touches (no space) a word that is neither filler nor another unit in a list."""
    left = re.search(rf"(?P<word>{_AN}+)(?P<sep>(?:[^\w\s]|_)+)$", before)
    right = re.match(rf"(?P<sep>(?:[^\w\s]|_)+)(?P<word>{_AN}+)", after)
    sides = [(left, memo.ends.get(span[0] - len(left["sep"])))] if left else []
    sides += [(right, memo.starts.get(span[1] + len(right["sep"])))] if right else []
    is_number = memo.spans[span].isdigit()
    for m, other in sides:
        word = m["word"].upper()
        if word in _FILLER or (is_number and word in _REFERENCES):  # "CHECK#101" is judged as a reference later
            continue
        numeric = is_number and other is not None and other.isdigit()
        if other is None or m["sep"] not in (",&+;" if numeric else ",&+;/"):
            return True
    return False


def _could_be_spaced_unit(unit: str, before: str, after: str, all_units: Iterable[str]) -> bool:
    """True for "10 A" or "10 - A" when the roll also has "10-A" (or "10A")."""
    def squash(text: str) -> str:
        return re.sub(r"[\W_]", "", text).casefold()
    others = {squash(u) for u in all_units if u.casefold() != unit.casefold()}
    prev, following = re.search(rf"({_AN}+)[ ./-]+$", before), re.match(rf"[ ./-]+({_AN}+)", after)
    return bool((prev and squash(prev.group(1) + unit) in others) or (following and squash(unit + following.group(1)) in others))


def _reads_as_date_or_reference(unit: str, before: str, after: str) -> bool:
    if not unit.isdigit():
        return False
    prev, following = re.search(r"([^\W\d_]+)[\s.,:#/_-]*$", before), re.match(r"[\s.,:#/_-]*([^\W\d_]+)", after)
    words = [m.group(1).upper() if m else "" for m in (prev, following)]
    by_month = any(w in _MONTHS for w in words) and (int(unit) <= 31 or 2000 <= int(unit) <= 2099)  # a day or a year
    return by_month or words[0] in _REFERENCES or words[1] in _COUNTED


def _is_bare_number(memo: _Memo, span: Span, before: str, clear_ends: set[int], label_seen: bool) -> bool:
    """True for an unlabelled number that nothing marks as a unit (see the module docstring)."""
    if not memo.spans[span].isdigit():
        return False
    link = re.search(r" ?(?:[,&+;]|,? ?\bAND\b) ?$", before, re.I)
    if link and span[0] - len(link.group()) in clear_ends:
        return False
    if not before.strip(" #(") or before.endswith("#"):
        return False
    prev = re.search(r"([^\W\d_]+)[\s.:#(/_-]*$", before)
    return label_seen or not prev or prev.group(1).upper() not in _BEFORE_A_NUMBER


def _classify(memo: _Memo, span: Span, all_units: list[str], clear_ends: set[int], label_seen: bool) -> _Mention:
    unit, text = memo.spans[span], memo.text
    before, after = text[max(0, span[0] - _CONTEXT):span[0]], text[span[1]:span[1] + _CONTEXT]
    label = re.search(r"([^\W\d_]+)[\s.:#-]*$", before)
    labelled = bool(label and label.group(1).upper() in _LABELS)
    region = _region_around(span, memo.noise)
    if region and not (labelled and region == span):
        added = re.search(r"(?:[&+]|\bAND) ?$", text[max(0, region[0] - _CONTEXT):region[0]], re.I)
        kind = "partial" if added else "noise"  # "4 & 11/2" may list units, so it can't be ignored
    elif _joined_to_unknown(memo, span, before, after) or _could_be_spaced_unit(unit, before, after, all_units):
        kind = "partial"
    elif not labelled and _reads_as_date_or_reference(unit, before, after):
        kind = "noise"
    elif not labelled and _is_bare_number(memo, span, before, clear_ends, label_seen):
        kind = "partial"
    else:
        kind = "clear"
    return _Mention(unit, span, kind, labelled)


def find_units(memo: str, units: Iterable[str], roll_units: Iterable[str] = ()) -> MemoUnits:
    """Which of `units` the memo names. `roll_units` are other known units, used only to spot look-alikes."""
    units = list(units)
    scanned = _scan(" ".join(memo.split()), units)
    label_seen = bool(re.search(rf"\b(?:{'|'.join(_LABELS)})\b", scanned.text, re.I))
    mentions: list[_Mention] = []
    clear_ends: set[int] = set()
    for span in scanned.spans:  # left to right, so a list can grow from a clear unit
        mentions.append(_classify(scanned, span, [*units, *roll_units], clear_ends, label_seen))
        if mentions[-1].kind == "clear":
            clear_ends.add(span[1])
    clear = {m.unit for m in mentions if m.kind == "clear"}
    noisy = {m.unit for m in mentions if m.kind == "noise"}
    labelled = any(m.labelled for m in mentions if m.kind == "clear")
    if any(m.kind == "partial" for m in mentions) or (noisy - clear and not labelled):
        return MemoUnits(ambiguous=tuple(sorted({m.unit for m in mentions})))
    return MemoUnits(named=tuple(sorted(clear)))
