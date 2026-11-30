from test_matching import details, pred, recipient, rule

from email_sorter.bridge_protocol import MailDetails, MailSummary
from email_sorter.matching import NEEDS_DETAILS, TABLE_STRING_LIMIT, evaluate
from email_sorter.rules.model import Operator, Rule

FULL = "a" * TABLE_STRING_LIMIT


def mail(prefix: str | None) -> MailSummary:
    return MailSummary(
        entry_id="e1",
        received_utc="2026-01-01T00:00:00Z",
        sender_name="Alice",
        sender_smtp="a@x.com",
        subject="hello",
        body_prefix=prefix,
    )


def body_rule(operator: Operator, *values: str) -> Rule:
    return rule(1, pred("body", operator, *values))


def test_a_short_prefix_is_the_whole_body_and_answers_without_details() -> None:
    candidate = body_rule("ends_with", "thanks")
    assert evaluate([candidate], mail("x" * 100 + " Thanks"), None) is candidate
    assert evaluate([candidate], mail("x" * 100), None) is None


def test_a_prefix_one_short_of_the_limit_is_still_the_whole_body() -> None:
    candidate = body_rule("ends_with", "b")
    assert evaluate([candidate], mail("a" * (TABLE_STRING_LIMIT - 2) + "b"), None) is candidate


def test_a_full_length_prefix_cannot_answer_ends_with() -> None:
    candidate = body_rule("ends_with", "a")
    assert evaluate([candidate], mail(FULL), None) is NEEDS_DETAILS


def test_a_null_prefix_needs_details_even_for_not_contains() -> None:
    candidate = body_rule("not_contains", "invoice")
    assert evaluate([candidate], mail(None), None) is NEEDS_DETAILS
    assert evaluate([candidate], mail(None), details(body="hello")) is candidate


def test_a_value_longer_than_the_casefolded_prefix_needs_details() -> None:
    assert evaluate([body_rule("starts_with", "ß" * 200)], mail(FULL), None) is NEEDS_DETAILS


def test_starts_with_values_all_within_the_prefix_answer_without_details() -> None:
    candidate = body_rule("starts_with", "aaa", "b")
    assert evaluate([candidate], mail(FULL), None) is candidate
    assert evaluate([body_rule("starts_with", "b", "c")], mail(FULL), None) is None


def test_starts_with_value_as_long_as_the_prefix_is_answered_without_details() -> None:
    assert evaluate([body_rule("starts_with", FULL)], mail(FULL), None) is not NEEDS_DETAILS


def test_starts_with_needs_details_when_any_value_is_too_long() -> None:
    assert evaluate([body_rule("starts_with", "a", "a" * 300)], mail(FULL), None) is NEEDS_DETAILS


def test_a_contains_hit_in_a_full_length_prefix_is_final() -> None:
    prefix = "a" * (TABLE_STRING_LIMIT - 4) + "Bill"
    candidate = body_rule("contains", "zzz", "bill")
    assert evaluate([candidate], mail(prefix), None) is candidate


def test_a_not_contains_hit_in_a_full_length_prefix_fails_the_rule() -> None:
    prefix = "a" * (TABLE_STRING_LIMIT - 4) + "Bill"
    assert evaluate([body_rule("not_contains", "zzz", "bill")], mail(prefix), None) is None


def test_a_contains_miss_in_a_full_length_prefix_needs_details() -> None:
    for operator in ("contains", "not_contains"):
        candidate = body_rule(operator, "bill")
        assert evaluate([candidate], mail(FULL), None) is NEEDS_DETAILS
    candidate = body_rule("contains", "bill")
    assert evaluate([candidate], mail(FULL), details(body=FULL + "bill")) is candidate
    assert evaluate([candidate], mail(FULL), details(body=FULL)) is None


def test_in_not_in_and_regex_need_the_full_body_when_the_prefix_is_full_length() -> None:
    for operator in ("in", "not_in", "regex"):
        assert evaluate([body_rule(operator, FULL)], mail(FULL), None) is NEEDS_DETAILS


def test_a_failing_prefix_predicate_decides_before_the_recipients_are_fetched() -> None:
    candidate = rule(1, pred("to", "in", "me@x.com"), pred("body", "contains", "invoice"))
    assert evaluate([candidate], mail("hello"), None) is None
    assert evaluate([candidate], mail(None), None) is NEEDS_DETAILS


def test_a_prefix_answered_body_predicate_leaves_the_recipients_to_the_details() -> None:
    candidate = rule(1, pred("to", "in", "me@x.com"), pred("body", "contains", "hello"))
    assert evaluate([candidate], mail("hello"), None) is NEEDS_DETAILS
    mine: MailDetails = details(recipient("to", "me@x.com"))
    assert evaluate([candidate], mail("hello"), mine) is candidate


def test_a_rule_with_only_prefix_answered_body_predicates_is_decided() -> None:
    candidate = rule(1, pred("body", "contains", "hello"), pred("body", "not_contains", "bye"))
    assert evaluate([candidate], mail("hello"), None) is candidate
