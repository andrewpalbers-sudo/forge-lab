"""pm-triage tests: normalization, strict parsing, the safety override and the eval. Offline only."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pm_triage.__main__ import main
from pm_triage.classifier import INVALID, FakeLLM, build_prompt, classify, parse_reply
from pm_triage.evaluate import DEFAULT_DATA, load_labeled, run_eval
from pm_triage.normalize import NormalizeError, normalize
from pm_triage.rules import safety_hits
from pm_triage.schema import Ticket
from pm_triage.triage import triage


class ScriptedLLM:
    """Returns one fixed reply and records the prompts it saw."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.reply


class BrokenLLM:
    def complete(self, prompt: str) -> str:
        raise TimeoutError("model unavailable")


def _ticket(text: str) -> Ticket:
    return Ticket(id="x1", channel="sms", unit="1A", contact="sms", text=text)


ROUTINE = json.dumps({"category": "plumbing", "urgency": "routine"})


# --- normalization ---------------------------------------------------------

def test_normalize_email_uses_headers_and_subject() -> None:
    raw = "Subject: Leak under sink\nFrom: tenant01@example.com\nUnit: 5b\n\nSlow leak,\n  bucket   under it."
    t = normalize({"id": "e1", "channel": "email", "raw": raw})
    assert t == Ticket("e1", "email", "5B", "tenant01@example.com", "Leak under sink. Slow leak, bucket under it.")


def test_normalize_email_finds_unit_in_body_when_header_missing() -> None:
    t = normalize({"id": "e2", "channel": "email", "raw": "Subject: Heat\n\nApt 3C radiator is cold."})
    assert t.unit == "3C"


def test_normalize_sms_strips_unit_prefix() -> None:
    t = normalize({"id": "s1", "channel": "sms", "raw": "Unit 4B:  toilet clogged"})
    assert (t.unit, t.contact, t.text) == ("4B", "sms", "toilet clogged")


def test_normalize_sms_keeps_colon_text_without_unit_prefix() -> None:
    t = normalize({"id": "s2", "channel": "sms", "raw": "help: sink leaking in unit 2a"})
    assert (t.unit, t.text) == ("2A", "help: sink leaking in unit 2a")


def test_normalize_form_fields() -> None:
    fields = {"unit": "1c", "name": "Tenant 3", "email": "tenant03@example.com", "description": " Mice  in kitchen "}
    t = normalize({"id": "f1", "channel": "form", "fields": fields})
    assert t == Ticket("f1", "form", "1C", "tenant03@example.com", "Mice in kitchen")


@pytest.mark.parametrize(
    "record",
    [
        {"id": "b1", "channel": "fax", "raw": "x"},
        {"id": "b2", "channel": "sms", "raw": None},
        {"id": "b3", "channel": "form", "fields": "not a dict"},
        {"id": "b4", "channel": "sms", "raw": "   "},
    ],
)
def test_normalize_rejects_bad_records(record: dict) -> None:
    with pytest.raises(NormalizeError):
        normalize(record)


def test_all_channels_produce_the_same_schema() -> None:
    channels = {normalize(r).channel for r in load_labeled(DEFAULT_DATA)}
    assert channels == {"email", "sms", "form"}


# --- strict reply parsing --------------------------------------------------

def test_parse_valid_reply() -> None:
    c = parse_reply(' {"category": "hvac", "urgency": "emergency"}\n')
    assert (c.category, c.urgency, c.valid) == ("hvac", "emergency", True)


@pytest.mark.parametrize(
    "reply",
    [
        "emergency",
        "NOT emergency",
        'Sure! {"category": "hvac", "urgency": "urgent"}',
        '{"category": "hvac", "urgency": "URGENT"}',
        '{"category": "roof", "urgency": "urgent"}',
        '{"category": "hvac"}',
        '{"category": "hvac", "urgency": "urgent", "note": "x"}',
        '{"category": ["hvac"], "urgency": "urgent"}',
        '[{"category": "hvac", "urgency": "urgent"}]',
        "",
    ],
)
def test_parse_rejects_anything_but_the_exact_format(reply: str) -> None:
    assert parse_reply(reply) == INVALID


def test_prompt_wraps_ticket_and_lists_labels() -> None:
    prompt = build_prompt(_ticket("toilet clogged"))
    assert "<ticket>\ntoilet clogged\n</ticket>" in prompt
    assert "emergency, urgent, routine" in prompt


def test_client_failure_is_invalid_not_a_crash() -> None:
    assert classify(_ticket("sink leak"), BrokenLLM()) == INVALID


# --- safety rules ----------------------------------------------------------

@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Strong gas smell near the stove", "gas"),
        ("smells like gas in the hall", "gas"),
        ("rotten eggs smell in the hallway", "gas"),
        ("Carbon monoxide detector beeping", "carbon monoxide"),
        ("the co alarm keeps going off", "carbon monoxide"),
        ("detector says CO level 60", "carbon monoxide"),
        ("small fire in the dryer vent", "fire"),
        ("smoke coming out of the oven", "fire"),
        ("fire alarm is going off in the hall", "fire"),
        ("outlet is sparking", "fire"),
        ("burning smell from the panel", "fire"),
        ("basement is flooding", "flood"),
        ("burst pipe under the sink", "flood"),
        ("water pouring through the ceiling", "flood"),
        ("no heat since last night", "no heat"),
        ("Furnace is dead", "no heat"),
        ("the boiler stopped", "no heat"),
    ],
)
def test_safety_rule_matches(text: str, rule: str) -> None:
    assert rule in safety_hits(text)


@pytest.mark.parametrize(
    "text",
    [
        "Gas stove igniter clicks before it lights",
        "fireplace screen is loose",
        "smoke alarm keeps chirping, needs a battery",
        "our fire extinguisher is expired",
        "co-signer paperwork for the lease",
        "Co. invoice attached",
        "one burner takes long to heat up",
        "the kitchen faucet drips",
    ],
)
def test_safety_rule_near_misses_do_not_match(text: str) -> None:
    assert safety_hits(text) == ()


def test_negated_safety_mention_still_escalates_by_design() -> None:
    assert safety_hits("no gas smell now but there was earlier") == ("gas",)


# --- triage: rules override the model --------------------------------------

def test_rules_override_a_model_that_says_routine() -> None:
    result = triage(_ticket("gas smell in the kitchen"), ScriptedLLM(ROUTINE))
    assert (result.urgency, result.model_urgency, result.rule_hits) == ("emergency", "routine", ("gas",))
    assert result.category == "plumbing" and result.escalated_by_rule


def test_rules_override_an_invalid_reply_and_flag_review() -> None:
    result = triage(_ticket("basement flooding"), ScriptedLLM("I think it is fine"))
    assert (result.urgency, result.needs_review) == ("emergency", True)


def test_model_urgency_kept_when_no_rule_matches() -> None:
    reply = json.dumps({"category": "pest", "urgency": "urgent"})
    result = triage(_ticket("mice in the kitchen"), ScriptedLLM(reply))
    assert (result.category, result.urgency, result.rule_hits, result.needs_review) == ("pest", "urgent", (), False)


def test_model_emergency_without_rule_is_not_downgraded() -> None:
    reply = json.dumps({"category": "structural", "urgency": "emergency"})
    result = triage(_ticket("part of the balcony collapsed"), ScriptedLLM(reply))
    assert result.urgency == "emergency" and not result.escalated_by_rule


def test_fake_llm_never_says_emergency() -> None:
    fake = FakeLLM()
    for rec in load_labeled(DEFAULT_DATA):
        reply = json.loads(fake.complete(build_prompt(normalize(rec))))
        assert reply["urgency"] != "emergency"


# --- eval ------------------------------------------------------------------

def test_fixture_has_60_synthetic_labeled_tickets() -> None:
    records = load_labeled(DEFAULT_DATA)
    assert len(records) == 60
    assert sum(r["label"]["urgency"] == "emergency" for r in records) >= 10
    text = DEFAULT_DATA.read_text(encoding="utf-8")
    assert "@" not in text.replace("@example.com", "")


def test_eval_rules_lift_emergency_recall_to_one() -> None:
    report = run_eval(DEFAULT_DATA, FakeLLM())
    assert report.tickets == 60
    assert report.model_emergency_recall == 0.0
    assert report.emergency_recall == 1.0
    assert 0.0 < report.category_accuracy < 1.0
    assert 0.0 < report.urgency_accuracy < 1.0


def test_eval_without_rules_would_miss_emergencies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pm_triage.triage.safety_hits", lambda text: ())
    report = run_eval(DEFAULT_DATA, FakeLLM())
    assert report.emergency_recall == 0.0


def test_eval_counts_false_alarms(tmp_path: Path) -> None:
    rows = [
        {"id": "a", "channel": "sms", "raw": "Unit 1A: no gas smell now", "label": {"category": "safety", "urgency": "routine"}},
        {"id": "b", "channel": "sms", "raw": "Unit 1B: basement flooding", "label": {"category": "plumbing", "urgency": "emergency"}},
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    report = run_eval(path, FakeLLM())
    assert (report.rule_escalations, report.rule_false_alarms, report.emergency_recall) == (2, 1, 1.0)


def test_eval_recall_is_none_without_emergencies(tmp_path: Path) -> None:
    row = {"id": "a", "channel": "sms", "raw": "Unit 1A: faucet drips", "label": {"category": "plumbing", "urgency": "routine"}}
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert run_eval(path, FakeLLM()).emergency_recall is None


def test_load_rejects_unknown_label(tmp_path: Path) -> None:
    row = {"id": "a", "channel": "sms", "raw": "Unit 1A: x", "label": {"category": "roof", "urgency": "routine"}}
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="label"):
        load_labeled(path)


# --- CLI -------------------------------------------------------------------

def test_cli_eval_fake_prints_the_three_metrics(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "category accuracy" in out and "urgency accuracy" in out
    assert "emergency recall      1.000  (model alone 0.000)" in out


def test_cli_eval_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval", "--fake", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["emergency_recall"] == 1.0 and data["tickets"] == 60


def test_cli_requires_fake(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval"]) == 2
    assert "--fake" in capsys.readouterr().err


def test_cli_bad_input_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval", "--fake", "--data", str(tmp_path / "missing.jsonl")]) == 2
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"id": "a", "channel": "fax", "raw": "x"}\n', encoding="utf-8")
    assert main(["triage", str(bad), "--fake"]) == 2


def test_cli_triage_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "in.jsonl"
    path.write_text('{"id": "r1", "channel": "sms", "raw": "Unit 2C: no heat tonight"}\n', encoding="utf-8")
    assert main(["triage", str(path), "--fake", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["ticket_id"], result["urgency"], result["rule_hits"]) == ("r1", "emergency", ["no heat"])


# --- review round: plain phrasings, near misses, robustness -----------------

@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("I smelled gas in the kitchen", "gas"),
        ("the stove is leaking gas", "gas"),
        ("gas is leaking from the stove", "gas"),
        ("carbon-monoxide alarm beeping", "carbon monoxide"),
        ("CO detector chirping low battery", "carbon monoxide"),
        ("the smoke alarms are going off", "fire"),
        ("fire alarm went off and won't stop", "fire"),
        ("smoke detector keeps going off", "fire"),
        ("outlet sparked when I plugged it in", "fire"),
        ("a pipe burst under the sink", "flood"),
        ("burst pipes in the basement", "flood"),
        ("water coming through the ceiling everywhere", "flood"),
        ("the heat isn't working", "no heat"),
        ("heat doesn't work", "no heat"),
        ("heating is not working", "no heat"),
        ("no heating since yesterday", "no heat"),
        ("furnace is broken, apartment freezing", "no heat"),
    ],
)
def test_safety_rule_matches_plain_phrasings(text: str, rule: str) -> None:
    assert rule in safety_hits(text)


@pytest.mark.parametrize(
    "text",
    [
        "heat is out of control, thermostat stuck at 85",
        "no heat lamp in bathroom",
        "our CO-OP board meeting",
        "Acme CO. delivered the fridge",
        "rotten egg in the fridge",
        "quote from flood insurance",
        "this closet organizer sparks joy",
    ],
)
def test_safety_rule_review_near_misses(text: str) -> None:
    assert safety_hits(text) == ()


def test_email_with_crlf_keeps_body() -> None:
    raw = "Subject: help\r\nFrom: tenant07@example.com\r\n\r\nThere is a gas smell"
    t = normalize({"id": "c1", "channel": "email", "raw": raw})
    assert t.text == "help. There is a gas smell" and safety_hits(t.text) == ("gas",)


def test_email_without_headers_keeps_every_paragraph() -> None:
    raw = "There is a gas smell in the kitchen.\n\nPlease send someone."
    t = normalize({"id": "c2", "channel": "email", "raw": raw})
    assert t.text == "There is a gas smell in the kitchen. Please send someone."


def test_email_body_line_that_looks_like_a_header_is_kept() -> None:
    t = normalize({"id": "c3", "channel": "email", "raw": "Note: gas leak in unit 3\nplease hurry"})
    assert (t.text, t.unit) == ("Note: gas leak in unit 3 please hurry", "3")


def test_unit_needs_a_digit() -> None:
    t = normalize({"id": "c4", "channel": "sms", "raw": "my a/c unit is leaking"})
    assert t.unit == ""


def test_form_null_fields_are_missing_not_none() -> None:
    with pytest.raises(NormalizeError):
        normalize({"id": "c5", "channel": "form", "fields": {"description": None}})
    t = normalize({"id": "c6", "channel": "form", "fields": {"unit": None, "description": "sink leak"}})
    assert (t.unit, t.contact) == ("", "")


class NonStringLLM:
    def complete(self, prompt: str) -> str:
        return None  # type: ignore[return-value]


def test_non_string_reply_goes_to_review() -> None:
    result = triage(_ticket("gas smell"), NonStringLLM())
    assert (result.urgency, result.needs_review) == ("emergency", True)


def test_cli_non_object_line_exits_2(tmp_path: Path) -> None:
    path = tmp_path / "in.jsonl"
    path.write_text("[1]\n", encoding="utf-8")
    assert main(["triage", str(path), "--fake"]) == 2
    assert main(["eval", "--fake", "--data", str(path)]) == 2


# --- review round 2: proximity rules and header detection -------------------

@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("The detector reads CO.", "carbon monoxide"),
        ("outlet sparks", "fire"),
        ("I saw sparks!", "fire"),
        ("flames coming from the stove", "fire"),
        ("the heat went out last night", "no heat"),
        ("heat's out", "no heat"),
        ("furnace died", "no heat"),
        ("furnace went out", "no heat"),
        ("heater is out of order", "no heat"),
        ("the boiler quit", "no heat"),
        ("water leaking through the ceiling", "flood"),
        ("the basement is under water", "flood"),
        ("smells gassy in here", "gas"),
        ("propane smell by the grill", "gas"),
    ],
)
def test_safety_rule_matches_round_two_phrasings(text: str, rule: str) -> None:
    assert rule in safety_hits(text)


@pytest.mark.parametrize(
    "text",
    ["heat lamp is broken", "please replace the spark plug on the mower", "oven takes long to heat up"],
)
def test_safety_rule_round_two_near_misses(text: str) -> None:
    assert safety_hits(text) == ()


def test_headerless_email_starting_with_header_word_keeps_that_line() -> None:
    raw = "Date: whenever works, but there is a gas smell\nplease come"
    t = normalize({"id": "h1", "channel": "email", "raw": raw})
    assert t.text == "Date: whenever works, but there is a gas smell please come"
    assert safety_hits(t.text) == ("gas",)


def test_unknown_header_does_not_end_the_header_block() -> None:
    raw = "From: tenant09@example.com\nCc: office@example.com\nSubject: Leak\n\nSink leaking"
    t = normalize({"id": "h2", "channel": "email", "raw": raw})
    assert (t.contact, t.text) == ("tenant09@example.com", "Leak. Sink leaking")


def test_unit_header_and_sms_with_colon() -> None:
    email = normalize({"id": "u1", "channel": "email", "raw": "Subject: x\nUnit: apartment 4b\n\nsink leak"})
    sms = normalize({"id": "u2", "channel": "sms", "raw": "Unit: 4B fire in kitchen"})
    assert (email.unit, sms.unit) == ("4B", "4B")


def test_unknown_header_line_text_is_kept() -> None:
    raw = "Subject: help\nUrgent: gas leak in kitchen\n\nplease come"
    t = normalize({"id": "h3", "channel": "email", "raw": raw})
    assert t.text == "help. Urgent: gas leak in kitchen please come"
    assert safety_hits(t.text) == ("gas",)
