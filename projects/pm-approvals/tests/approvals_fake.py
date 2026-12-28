"""Canned offline client. It finds the job from the prompt's `<job id="...">` tag and returns a
fixed reply; it never opens jobs.csv. J1 is correct, J2 states the estimate one cent off,
J3 adds an amount that is neither the estimate nor the limit, J12 names only J1 (wrong id).
"""
from __future__ import annotations

import re

TAG = re.compile(r'<job id="([^"]+)">')

CANNED: dict[str, str] = {
    "J1": "Hi, job J1: Northgate Plumbing quotes $1,250.00 to replace the water heater at 12 Elm, "
          "above your $500.00 limit. Reply APPROVE J1 or DECLINE J1.",
    "J2": "Job J2: Ridge Roofing estimates $3,199.99 for the roof patch, over your $1,000.00 limit.",
    "J3": "Job J3: Bright Electric quotes $2,400.00 (panel) plus $900.00 for permits; limit $750.00.",
    "J12": "Job J1: Oakline Painting quotes $1,800.00 for unit 4B, above the $1,000.00 limit.",
}


class CannedClient:
    def complete(self, prompt: str) -> str:
        found = TAG.search(prompt)
        return CANNED.get(found.group(1), "") if found else ""
