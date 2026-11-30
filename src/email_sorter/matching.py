"""Decides which rule a mail belongs to, asking for its details only when a rule needs them."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from email_sorter.bridge_protocol import MailDetails, MailSummary
from email_sorter.rules.model import Predicate, Rule

# Outlook's Table view cuts every string column at this many characters.
TABLE_STRING_LIMIT = 255

# Fields the summary cannot answer: they need the recipients or the whole body.
_DETAIL_FIELDS = ("to", "cc", "body")
_NAME_OPERATORS = ("contains", "not_contains")


@dataclass(frozen=True)
class NeedsDetails:
    """The mail cannot be decided until its details are fetched."""


NEEDS_DETAILS = NeedsDetails()


def _summary_texts(predicate: Predicate, summary: MailSummary) -> list[str]:
    """The strings of the summary that a `from` or `subject` predicate tests."""
    if predicate.field == "subject":
        return [summary["subject"]]
    smtp = summary["sender_smtp"] or ""
    return [smtp, summary["sender_name"]] if predicate.operator in _NAME_OPERATORS else [smtp]


def _detail_texts(predicate: Predicate, details: MailDetails) -> list[str]:
    """The strings of the details that a `to`, `cc` or `body` predicate tests."""
    if predicate.field == "body":
        return [details["body"]]
    texts: list[str] = []
    for recipient in details["recipients"]:
        if recipient["type"] == predicate.field:
            texts.append(recipient["smtp"])
            if predicate.operator in _NAME_OPERATORS:
                texts.append(recipient["name"])
    return texts


_MATCHERS: dict[str, Callable[[Predicate, str], bool]] = {
    "in": lambda predicate, text: text.casefold() in predicate.values,
    "contains": lambda predicate, text: any(value in text.casefold() for value in predicate.values),
    "starts_with": lambda predicate, text: text.casefold().startswith(predicate.values),
    "ends_with": lambda predicate, text: text.casefold().endswith(predicate.values),
    "regex": lambda predicate, text: any(pattern.search(text) for pattern in predicate.patterns),
}


def _holds(predicate: Predicate, texts: list[str]) -> bool:
    """Whether the predicate holds for the texts; `not_*` holds when no text matches."""
    matcher = _MATCHERS[predicate.operator.removeprefix("not_")]
    hit = any(matcher(predicate, text) for text in texts)
    return not hit if predicate.operator.startswith("not_") else hit


def _prefix_answer(predicate: Predicate, summary: MailSummary) -> bool | None:
    """Whether a `body` predicate holds as far as the body prefix can tell, else `None`."""
    prefix = summary["body_prefix"]
    if prefix is None:
        return None
    if len(prefix) < TABLE_STRING_LIMIT:
        return _holds(predicate, [prefix])
    folded = prefix.casefold()
    if predicate.operator == "starts_with":
        if all(len(value) <= len(folded) for value in predicate.values):
            return _holds(predicate, [prefix])
    elif predicate.operator in _NAME_OPERATORS and any(
        value in folded for value in predicate.values
    ):
        return _holds(predicate, [prefix])
    return None


def _decide(rule: Rule, summary: MailSummary, details: MailDetails | None) -> bool | NeedsDetails:
    """Whether the rule matches, or `NEEDS_DETAILS` when only the details can tell."""
    from_summary = [p for p in rule.predicates if p.field not in _DETAIL_FIELDS]
    from_details = [p for p in rule.predicates if p.field in _DETAIL_FIELDS]
    if not all(_holds(p, _summary_texts(p, summary)) for p in from_summary):
        return False
    undecided: list[Predicate] = []
    for predicate in from_details:
        answer = _prefix_answer(predicate, summary) if predicate.field == "body" else None
        if answer is False:
            return False
        if answer is None:
            undecided.append(predicate)
    if not undecided:
        return True
    if details is None:
        return NEEDS_DETAILS
    return all(_holds(p, _detail_texts(p, details)) for p in undecided)


def evaluate(
    rules: Sequence[Rule], summary: MailSummary, details: MailDetails | None
) -> Rule | NeedsDetails | None:
    """The first rule that matches the mail, `None` if none does, or `NEEDS_DETAILS`.

    `NEEDS_DETAILS` comes back only for the first rule left undecided; call again with the
    details to get its answer.
    """
    for rule in rules:
        decision = _decide(rule, summary, details)
        if isinstance(decision, NeedsDetails):
            return decision
        if decision:
            return rule
    return None
