"""Draft an owner approval request with an LLM, then check its facts in code.

A draft is kept (`model`) only if it names the job_id as a whole token, the vendor, and the
estimate and limit formatted like `$1,250.00`, and every dollar amount in it is the estimate
or the limit. Otherwise a fixed template replaces it (`fallback`), with the reasons.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from .jobs import Job

# `$` then digits with optional thousands commas and optional decimals. Decimals other than
# exactly two, or commas in the wrong places, make the amount unreadable (a fallback reason).
_MONEY = re.compile(r"\$[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?(?![0-9])")
_WELL_FORMED = re.compile(r"\$(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{2})?")
_TOKEN_CHARS = "A-Za-z0-9_-"


class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class Draft:
    job_id: str
    status: str  # "model" or "fallback"
    text: str
    reasons: list[str] = field(default_factory=list)


def money(cents: int) -> str:
    """125000 -> '$1,250.00'."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def _amount_cents(token: str) -> int | None:
    """'$1,250.00' -> 125000; a malformed amount -> None."""
    if not _WELL_FORMED.fullmatch(token):
        return None
    whole, _, frac = token[1:].replace(",", "").partition(".")
    return int(whole) * 100 + int(frac or 0)


def _has_token(text: str, token: str) -> bool:
    pattern = rf"(?<![{_TOKEN_CHARS}]){re.escape(token)}(?![{_TOKEN_CHARS}])"
    return re.search(pattern, text) is not None


def check_draft(job: Job, text: str) -> list[str]:
    """Every reason the draft can't be sent as written; empty means it passes."""
    if not text.strip():
        return ["empty reply"]
    reasons: list[str] = []
    if not _has_token(text, job.job_id):
        reasons.append(f"job_id {job.job_id} missing")
    if job.vendor not in text:
        reasons.append(f"vendor {job.vendor} missing")
    found = _MONEY.findall(text)
    for name, cents in (("estimate", job.estimate_cents), ("limit", job.limit_cents)):
        if money(cents) not in found:
            reasons.append(f"{name} {money(cents)} missing")
    allowed = {job.estimate_cents, job.limit_cents}
    for token in found:
        cents = _amount_cents(token)
        if cents is None:
            reasons.append(f"unreadable amount {token}")
        elif cents not in allowed:
            reasons.append(f"extra amount {token}")
    return reasons


def fallback_text(job: Job) -> str:
    return (
        f"Approval needed for job {job.job_id} ({job.owner}).\n"
        f"Vendor: {job.vendor}\n"
        f"Work: {job.description}\n"
        f"Estimate: {money(job.estimate_cents)}, above your approval limit of {money(job.limit_cents)}.\n"
        f"Reply APPROVE {job.job_id} or DECLINE {job.job_id}.\n"
    )


def build_prompt(job: Job) -> str:
    return (
        "Write a short, polite request asking a property owner to approve a repair.\n"
        "Use the job id, vendor and both dollar amounts exactly as given, and no other amounts.\n"
        f'<job id="{job.job_id}">\n'
        f"owner: {job.owner}\nvendor: {job.vendor}\ndescription: {job.description}\n"
        f"estimate: {money(job.estimate_cents)}\nlimit: {money(job.limit_cents)}\n"
        "</job>"
    )


def draft_one(job: Job, client: LLMClient) -> Draft:
    try:
        reply = client.complete(build_prompt(job))
    except Exception as e:  # a failed call must never leave a job without a request
        return Draft(job.job_id, "fallback", fallback_text(job), [f"client error: {type(e).__name__}"])
    if not isinstance(reply, str):
        return Draft(job.job_id, "fallback", fallback_text(job), ["reply is not text"])
    reasons = check_draft(job, reply)
    if reasons:
        return Draft(job.job_id, "fallback", fallback_text(job), reasons)
    return Draft(job.job_id, "model", reply, [])


def draft_all(jobs: list[Job], client: LLMClient) -> list[Draft]:
    return [draft_one(job, client) for job in jobs]
