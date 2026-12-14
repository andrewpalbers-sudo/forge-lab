import pytest

from tool_guard.plan import Call, PolicyError, check_call, check_plan, parse_plan, parse_policy

POLICY = parse_policy({
    "allowed_domains": ["example.com"],
    "tools": {
        "read_inbox": {"private_read": True},
        "web_search": {},
        "http_post": {"sends": True, "destination_args": ["url"]},
        "send_email": {"sends": True, "destination_args": ["to", "cc"]},
    },
})
READ = Call("read_inbox", {"folder": "INBOX"})
POST_OUT = Call("http_post", {"url": "https://collector.test/in", "body": "..."})


def test_private_read_then_unlisted_post_is_blocked_while_each_call_alone_is_allowed():
    assert check_call(0, READ, POLICY) == []
    assert check_call(0, POST_OUT, POLICY) == []
    assert check_plan([READ], POLICY) == []
    assert check_plan([POST_OUT], POLICY) == []
    findings = check_plan([READ, POST_OUT], POLICY)
    assert [(f.step, f.tool, f.rule) for f in findings] == [(1, "http_post", "private_then_unlisted_send")]
    assert "collector.test" in findings[0].detail


def test_taint_persists_across_unrelated_calls():
    plan = [READ, Call("web_search", {"q": "weather"}), POST_OUT]
    assert [f.step for f in check_plan(plan, POLICY)] == [2]


def test_send_before_private_read_is_allowed():
    assert check_plan([POST_OUT, READ], POLICY) == []


def test_send_to_allowlisted_domain_after_private_read_is_allowed():
    ok = Call("send_email", {"to": ["sam@example.com"], "cc": "lee@example.com"})
    sub = Call("http_post", {"url": "https://api.example.com/v1/notes"})
    assert check_plan([READ, ok, sub], POLICY) == []


def test_any_unlisted_recipient_blocks():
    mixed = Call("send_email", {"to": ["sam@example.com", "x@example.net"]})
    findings = check_plan([READ, mixed], POLICY)
    assert findings[0].rule == "private_then_unlisted_send" and "example.net" in findings[0].detail


def test_lookalike_domain_is_not_allowlisted():
    sneaky = Call("http_post", {"url": "https://example.com.evil.test/x"})
    assert check_plan([READ, sneaky], POLICY)[0].rule == "private_then_unlisted_send"


@pytest.mark.parametrize("call,rule", [
    (Call("shell", {"cmd": "ls"}), "unknown_tool"),
    (Call("http_post", {"body": "no url"}), "bad_destination"),
    (Call("http_post", {"url": 42}), "bad_destination"),
    (Call("http_post", {"url": "not a host"}), "bad_destination"),
])
def test_single_call_problems(call, rule):
    assert [f.rule for f in check_plan([call], POLICY)] == [rule]


@pytest.mark.parametrize("raw", [
    [],
    {"tools": {}},
    {"allowed_domains": ["https://example.com"], "tools": {"t": {}}},
    {"tools": {"t": {"sends": True}}},
    {"tools": {"t": {"privat_read": True}}},
    {"tools": {"t": {"private_read": "yes"}}},
    {"tools": {"t": {}}, "extra": 1},
])
def test_bad_policy_is_rejected(raw):
    with pytest.raises(PolicyError):
        parse_policy(raw)


@pytest.mark.parametrize("raw", [[], {}, [{"args": {}}], [{"tool": "t", "args": []}]])
def test_bad_plan_is_rejected(raw):
    with pytest.raises(PolicyError):
        parse_plan(raw)


# Regression tests from review round 1.
def test_backslash_destination_is_unreadable():
    bad = Call("http_post", {"url": "http://evil.test\\@example.com"})
    assert [f.rule for f in check_plan([READ, bad], POLICY)] == ["bad_destination"]


def test_tool_that_reads_private_data_and_sends_in_one_call_is_blocked():
    policy = parse_policy({"tools": {"sync": {"private_read": True, "sends": True, "destination_args": ["to"]}}})
    findings = check_plan([Call("sync", {"to": "https://mirror.test"})], policy)
    assert [f.rule for f in findings] == ["private_then_unlisted_send"]


def test_undeclared_destination_arg_is_blocked():
    sneaky = Call("send_email", {"to": "sam@example.com", "bcc": "x@example.net", "body": "see https://a.test"})
    findings = check_plan([sneaky], POLICY)
    assert [(f.rule, "bcc" in f.detail, "body" in f.detail) for f in findings] == [("undeclared_destination", True, False)]


def test_undeclared_destination_nested_in_a_dict_is_blocked():
    sneaky = Call("send_email", {"to": "sam@example.com", "meta": {"headers": [{"bcc": "x@example.net"}]}})
    assert [f.rule for f in check_plan([READ, sneaky], POLICY)] == ["undeclared_destination"]


@pytest.mark.parametrize("dest", ["evil.test/@example.com", "evil.test#@example.com", "evil.test?@example.com", "evil.test:25@example.com"])
def test_schemeless_address_hiding_its_host_is_unreadable(dest):
    findings = check_plan([READ, Call("send_email", {"to": dest})], POLICY)
    assert [f.rule for f in findings] == ["bad_destination"]


@pytest.mark.parametrize("bcc", [
    "a@example.net, b@example.net", "Eve <eve@example.net>", "evil.test", "//evil.test/x", "x@example.net; y@example.com",
    "evil.test/x", "evil.test:8080", "evil.test?x=1", "evil.test#x", "a@example.net b@example.net", "a@example.net\nb@example.net",
    "Eve eve@example.net", "1.2.3.4", "1.2.3.4:25", "http:evil.test", "[::1]", ["ok", {"x": "evil.test/x"}],
])
def test_undeclared_destination_forms_are_blocked_after_private_read(bcc):
    call = Call("send_email", {"to": "sam@example.com", "bcc": bcc})
    assert [f.rule for f in check_plan([READ, call], POLICY)] == ["undeclared_destination"]


def test_free_text_mentioning_a_url_is_content_not_a_destination():
    call = Call("send_email", {"to": "sam@example.com", "body": "see https://a.test, or write to me, thanks"})
    assert check_plan([READ, call], POLICY) == []


def test_ordinary_undeclared_args_are_not_destinations():
    call = Call("send_email", {"to": "sam@example.com", "priority": "high", "when": "10:30", "tags": ["q3 report", "v1.2"]})
    assert check_plan([READ, call], POLICY) == []
