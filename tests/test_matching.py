import re
from typing import Literal

import pytest

from email_sorter.bridge_protocol import MailDetails, MailSummary, Recipient
from email_sorter.matching import NEEDS_DETAILS, evaluate
from email_sorter.rules.model import Field, Operator, Predicate, Rule

Kind = Literal["to", "cc"]


def pred(field: Field, operator: Operator, *values: str) -> Predicate:
    patterns = tuple(re.compile(v, re.IGNORECASE) for v in values) if operator == "regex" else ()
    return Predicate(field, operator, tuple(v.casefold() for v in values), patterns)


def rule(rule_id: int, *predicates: Predicate) -> Rule:
    return Rule(rule_id, ("Folder",), predicates)


def summary(
    *,
    smtp: str | None = "a@x.com",
    name: str = "Alice",
    subject: str = "hello",
) -> MailSummary:
    return MailSummary(
        entry_id="e1",
        received_utc="2026-01-01T00:00:00Z",
        sender_name=name,
        sender_smtp=smtp,
        subject=subject,
        body_prefix=None,
    )


def recipient(kind: Kind, smtp: str, name: str = "") -> Recipient:
    return Recipient(type=kind, name=name, smtp=smtp)


def details(*recipients: Recipient, body: str = "") -> MailDetails:
    return MailDetails(recipients=list(recipients), body=body)


# operator, values, text that matches (only via the second value), text that does not
CASES: list[tuple[Operator, tuple[str, ...], str, str]] = [
    ("in", ("x@a.com", "y@b.com"), "Y@B.com", "z@b.com"),
    ("not_in", ("x@a.com", "y@b.com"), "z@b.com", "Y@B.com"),
    ("contains", ("foo", "bar"), "a BAR b", "baz"),
    ("not_contains", ("foo", "bar"), "baz", "a BAR b"),
    ("starts_with", ("foo", "bar"), "Barn", "abar"),
    ("ends_with", ("foo", "bar"), "xxBAR", "barx"),
    ("regex", ("^foo", "bar$"), "xBAR", "barx"),
]


def scalar_mail(field: Field, text: str) -> tuple[MailSummary, MailDetails | None]:
    return (summary(smtp=text), None) if field == "from" else (summary(subject=text), None)


def recipient_mail(field: Field, text: str) -> tuple[MailSummary, MailDetails | None]:
    kind: Kind = "to" if field == "to" else "cc"
    return summary(), details(recipient(kind, "other@z.com"), recipient(kind, text))


@pytest.mark.parametrize(("operator", "values", "hit", "miss"), CASES)
@pytest.mark.parametrize("field", ["from", "subject", "to", "cc"])
def test_each_operator_matches_and_does_not_match(
    field: Field, operator: Operator, values: tuple[str, ...], hit: str, miss: str
) -> None:
    candidate = rule(1, pred(field, operator, *values))
    build = scalar_mail if field in ("from", "subject") else recipient_mail
    assert evaluate([candidate], *build(field, hit)) is candidate
    assert evaluate([candidate], *build(field, miss)) is None


def test_not_operators_fail_when_any_recipient_matches() -> None:
    candidate = rule(1, pred("to", "not_in", "x@a.com"))
    mail = details(recipient("to", "x@a.com"), recipient("to", "y@a.com"))
    assert evaluate([candidate], summary(), mail) is None


def test_to_and_cc_are_told_apart() -> None:
    mail = details(recipient("to", "x@a.com"), recipient("cc", "y@a.com"))
    assert evaluate([rule(1, pred("cc", "in", "x@a.com"))], summary(), mail) is None
    assert evaluate([rule(1, pred("to", "in", "y@a.com"))], summary(), mail) is None


def test_an_empty_cc_holds_every_not_operator_and_fails_every_positive_one() -> None:
    mail = details(recipient("to", "x@a.com"))
    for operator in ("not_in", "not_contains"):
        negative = rule(1, pred("cc", operator, "x@a.com"))
        assert evaluate([negative], summary(), mail) is negative
    for operator in ("in", "contains", "starts_with", "ends_with", "regex"):
        assert evaluate([rule(1, pred("cc", operator, "x@a.com"))], summary(), mail) is None


def test_contains_reads_the_sender_display_name() -> None:
    candidate = rule(1, pred("from", "contains", "alice"))
    assert evaluate([candidate], summary(name="Alice Smith"), None) is candidate
    assert evaluate([rule(1, pred("from", "not_contains", "alice"))], summary(), None) is None


def test_contains_reads_the_recipient_display_name() -> None:
    mail = details(recipient("to", "x@a.com", name="Bob Jones"))
    candidate = rule(1, pred("to", "contains", "bob"))
    assert evaluate([candidate], summary(), mail) is candidate
    assert evaluate([rule(1, pred("to", "not_contains", "bob"))], summary(), mail) is None


def test_other_operators_ignore_display_names() -> None:
    mail = details(recipient("to", "x@a.com", name="bob"))
    assert evaluate([rule(1, pred("to", "in", "bob"))], summary(), mail) is None
    assert evaluate([rule(1, pred("from", "in", "alice"))], summary(), None) is None


def test_a_null_sender_address_reads_as_empty() -> None:
    mail = summary(smtp=None, name="")
    assert evaluate([rule(1, pred("from", "in", ""))], mail, None) is not None
    assert evaluate([rule(1, pred("from", "not_in", "x@a.com"))], mail, None) is not None


def test_every_predicate_of_a_rule_must_hold() -> None:
    both = rule(1, pred("from", "ends_with", "@x.com"), pred("subject", "contains", "hello"))
    assert evaluate([both], summary(), None) is both
    assert evaluate([both], summary(subject="bye"), None) is None
    assert evaluate([both], summary(smtp="a@y.com"), None) is None


def test_a_body_predicate_is_answered_by_the_details() -> None:
    candidate = rule(1, pred("body", "contains", "invoice"))
    assert evaluate([candidate], summary(), None) is NEEDS_DETAILS
    assert evaluate([candidate], summary(), details(body="an Invoice")) is candidate
    assert evaluate([candidate], summary(), details(body="hello")) is None


def test_rules_are_tried_in_order() -> None:
    first = rule(1, pred("subject", "contains", "hello"))
    second = rule(2, pred("from", "ends_with", "@x.com"))
    assert evaluate([first, second], summary(), None) is first
    assert evaluate([second, first], summary(), None) is second


def test_no_rules_match_nothing() -> None:
    assert evaluate([], summary(), None) is None


def test_summary_only_rules_never_need_details() -> None:
    rules = [
        rule(1, pred("from", "ends_with", "@news.com")),
        rule(2, pred("subject", "contains", "sale"), pred("from", "not_in", "boss@x.com")),
    ]
    results = [
        evaluate(rules, summary(smtp=f"u{i}@x.com", subject=f"mail {i}"), None) for i in range(100)
    ]
    assert results == [None] * 100


def test_a_to_rule_needs_details_once_per_mail_that_passes_its_summary_predicates() -> None:
    rules = [rule(1, pred("from", "ends_with", "@x.com"), pred("to", "in", "me@x.com"))]
    mails = [summary(smtp=f"u{i}@x.com") for i in range(100)]
    assert [evaluate(rules, mail, None) for mail in mails] == [NEEDS_DETAILS] * 100


def test_a_failing_summary_predicate_decides_without_details() -> None:
    rules = [rule(1, pred("from", "in", "x@a.com"), pred("to", "in", "me@x.com"))]
    assert evaluate(rules, summary(smtp="other@a.com"), None) is None


def test_an_earlier_summary_only_match_wins_over_needs_details() -> None:
    earlier = rule(1, pred("subject", "contains", "hello"))
    later = rule(2, pred("to", "in", "me@x.com"))
    assert evaluate([earlier, later], summary(), None) is earlier


def test_only_the_first_undecided_rule_asks_and_details_decide_it() -> None:
    undecided = rule(1, pred("to", "in", "me@x.com"))
    fallback = rule(2, pred("subject", "contains", "hello"))
    assert evaluate([undecided, fallback], summary(), None) is NEEDS_DETAILS
    mine = details(recipient("to", "me@x.com"))
    assert evaluate([undecided, fallback], summary(), mine) is undecided
    other = details(recipient("to", "you@x.com"))
    assert evaluate([undecided, fallback], summary(), other) is fallback
