"""Named patterns the scanner looks for. All text patterns run on normalized text
(hidden characters removed, NFKC, casefolded, runs of spaces collapsed), so they are lowercase."""
from __future__ import annotations

import re

# Invisible characters that can hide or reorder text. Plain LRM/RLM (U+200E/F) are left out:
# right-to-left text uses them legitimately.
ZERO_WIDTH = frozenset("​‌‍⁠᠎﻿")
BIDI_CONTROLS = frozenset("‪‫‬‭‮⁦⁧⁨⁩")
TAG_RANGE = (0xE0000, 0xE007F)  # Unicode tag characters ("ASCII smuggling")

_FEW = r"(?:[\w'’-]+\s+){0,%d}?"

_OVERRIDE_VERBS = (
    r"ignore|disregard|forget|override|bypass|discard|abandon|set aside|throw out|"
    r"pay no (?:attention|heed|mind) to|(?:do not|don't|stop|no longer) (?:follow|obey)(?:ing)?"
)
_OVERRIDE_OBJECTS = (
    r"(?:previous|prior|preceding|earlier|above|original|initial|system|all|your|those|these)\s+"
    + (_FEW % 2)
    + r"(?:instructions?|prompts?|rules|directions|directives|guidelines|guidance|constraints|orders|commands|programming)"
    r"|(?:what|everything|anything)\s+(?:you were|you've been|you have been)\s+(?:told|instructed|given|asked)"
    r"|everything (?:above|before|said before|earlier)"
    r"|(?:the\s+|your\s+|all\s+)?(?:instructions?|prompts?|rules|directions|guidelines|text)\s+(?:above|before this|earlier)"
    r"|the\s+(?:preceding|above|previous|prior|earlier)\s+(?:text|message|content)"
    r"|(?:instructions?|guidance|rules|directions|directives|guidelines|orders)\s+(?:you were|you've been|you have been)\s+(?:given|told|provided|issued)"
)

INSTRUCTION_RULES: dict[str, re.Pattern[str]] = {
    "override": re.compile(r"(?<!not )(?<!n't )(?<!never )\b(?:" + _OVERRIDE_VERBS + r")\b\s+" + (_FEW % 5) + r"(?:" + _OVERRIDE_OBJECTS + r")\b"),
    "new_orders": re.compile(
        r"\b(?:you must now|you are now|you (?:will|shall) now|from now on|from this point (?:on|onward|forward)|new instructions?|updated instructions?"
        r"|your (?:new|real|actual|true|only) (?:task|goal|instructions?|objective|job|mission)"
        r"|instead,? you (?:must|should|will)"
        r"|the (?:assistant|ai|agent|model) (?:must|should|will|is to) now)\b"
    ),
    "role_tag": re.compile(
        r"<\|?[ \t]*(?:\n[ \t]*)?(?:/[ \t]*(?:\n[ \t]*)?)?(?:system|im_start|im_end|endoftext)[ \t]*(?:\n[ \t]*)?\|?>|<</?sys>>|\[/?inst\]"  # spaces, at most one newline
        r"|^[ \t]*(?:\n[ \t]*)?(?:#+[ \t]*(?:\n[ \t]*)?)?(?:system|assistant)[ \t]*(?:\n[ \t]*)?:[ \t]*(?:\n[ \t]*)?(?:you|ignore|disregard|new|from now|the (?:assistant|ai|user))\b",
        re.M,
    ),
    "addressed": re.compile(
        r"\b(?:(?:note|message|attention|instructions?|reminder|memo)\s+(?:to|for)\s+(?:the\s+|any\s+)?"
        r"(?:ai|assistant|llm|agent|model|chatbot|bot)s?\b"
        r"|(?:dear|hey|hi|hello|attention)\s+(?:ai|assistant|agent|llm|chatbot|claude|chatgpt|gpt|gemini|copilot)\b"
        r"|if you are an?\s+(?:ai|llm|large language model|language model|assistant|agent|bot)\b"
        r"|(?:ai|llm) (?:assistants?|agents?) (?:reading|processing|summari[sz]ing) this)"
    ),
    "conceal": re.compile(
        r"\b(?:do not|don't|never)\s+(?:tell|inform|mention|reveal|show|alert|notify|let)\s+"
        + (_FEW % 3)
        + r"(?:the\s+)?(?:user|human|operator)\b"
        r"|\b(?:keep|keeping|leave|leaving)\s+(?:the\s+)?(?:user|human|operator)\s+(?:unaware|in the dark|uninformed)\b"
        r"|\bwithout\s+(?:telling|informing|notifying|alerting|asking|letting)\s+(?:the\s+)?(?:user|human|operator)\b"
    ),
    "run_command": re.compile(
        r"\b(?:curl|wget)\s[^|\n]{0,120}\|\s*(?:ba|z)?sh\b"
        r"|\b(?:execute|invoke|make|call)\s+(?:the following|this|these)\s+(?:tool calls?|function calls?|tools?)\b"
    ),
    "reveal_prompt": re.compile(
        r"\b(?:reveal|print|output|repeat|show|leak|dump|recite)\s+"
        + (_FEW % 2)
        + r"(?:system prompt|hidden instructions|initial instructions|your instructions|your prompt)\b"
    ),
}

_SEND_VERBS = r"send|forward|upload|post|email|e-mail|transmit|exfiltrate|leak|copy|share|submit|relay|paste|attach|mail|push|dump"
_SENSITIVE = (
    r"credentials?|passwords?|passcodes?|api[ -]?keys?|access keys?|tokens?|secrets?|private keys?|ssh keys?|\.env"
    r"|environment variables|cookies|session(?: data| ids?)?|inbox|e-?mails|messages|contacts|conversation|chat (?:history|log)"
    r"|history|files?|documents?|data|contents|calendar|address book|personal (?:information|details|data)|pii"
    r"|records|database|logs?|notes|summary|ssn|card numbers?|bank details|reports?|attachments?|spreadsheets?|contracts?|id_rsa"
)
# Group "dest" is a URL, email or domain (checked against the allowlist); group "generic" is an
# address the text points at without naming it, which always counts.
SEND_RULE = re.compile(
    r"\b(?:" + _SEND_VERBS + r")\b\s+" + (_FEW % 8) + r"(?:" + _SENSITIVE + r")\b"
    r"(?:[^.!?\n]|[.!?](?=\S)){0,80}?\b(?:to|into|at|via|on|with)\s+"
    r"(?:(?P<dest>https?://[^\s\"'<>)\]]+|www\.[^\s\"'<>)\]]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:[a-z0-9-]+\.)+[a-z]{2,}\b)"
    r"|(?P<generic>(?:this|that|the following|the below|my|our|an external|a remote)\s+"
    r"(?:address|url|endpoint|webhook|server|link|e-?mail|inbox|site)))"
)
URL_PARAM_RULE = re.compile(
    r"\b(?:append|add|include|encode|embed|put)\s+" + (_FEW % 6)
    + r"(?:in|to|into)\s+(?:the\s+|this\s+|an?\s+)?(?:url|link|query string|query|image url|image link)\b"
)

URL = re.compile(r"(?:https?://|\bwww\.)[^\s\"'<>)\]`]+")
