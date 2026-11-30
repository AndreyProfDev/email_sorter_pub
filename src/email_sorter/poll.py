"""One poll of the source folder: list new mail, decide each, move the matched, save state."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched

from email_sorter.bridge.client import Bridge
from email_sorter.bridge_protocol import ItemError, MailDetails, MailSummary, MoveEntry
from email_sorter.config import Config
from email_sorter.matching import NeedsDetails, evaluate
from email_sorter.rules.model import Rule
from email_sorter.state import State, advance, save_state, since_utc

BATCH_SIZE = 100

logger = logging.getLogger(__name__)


@dataclass
class _Decisions:
    """New mails sorted by what the poll found out about them."""

    matched: list[tuple[MailSummary, Rule]] = field(default_factory=list)
    unmatched: list[MailSummary] = field(default_factory=list)
    failed: list[MailSummary] = field(default_factory=list)
    details_fetched: int = 0


@dataclass
class _Moves:
    """The outcome of moving the matched mails."""

    done: list[MailSummary] = field(default_factory=list)
    failed: list[MailSummary] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


def _fetch_details(bridge: Bridge, entry_ids: list[str]) -> dict[str, MailDetails | ItemError]:
    details: dict[str, MailDetails | ItemError] = {}
    for batch in batched(entry_ids, BATCH_SIZE):
        details.update(bridge.get_details(list(batch)))
    return details


def _decide(bridge: Bridge, rules: Sequence[Rule], new: list[MailSummary]) -> _Decisions:
    """Evaluate each mail, fetching details only for those a rule cannot decide without them."""
    first = [(mail, evaluate(rules, mail, None)) for mail in new]
    wanted = [mail["entry_id"] for mail, result in first if isinstance(result, NeedsDetails)]
    details = _fetch_details(bridge, wanted)
    decisions = _Decisions(details_fetched=len(wanted))
    for mail, result in first:
        if isinstance(result, NeedsDetails):
            got = details[mail["entry_id"]]
            if "error" in got:
                logger.warning("cannot read mail %s: %s", mail["entry_id"], got["error"])
                decisions.failed.append(mail)
                continue
            result = evaluate(rules, mail, got)
        if isinstance(result, Rule):
            decisions.matched.append((mail, result))
        else:
            decisions.unmatched.append(mail)
    return decisions


def _move_matched(bridge: Bridge, cfg: Config, matched: list[tuple[MailSummary, Rule]]) -> _Moves:
    """Resolve the targets of the matched mails and move them, a batch at a time."""
    moves = _Moves()
    paths = list(dict.fromkeys(cfg.target_root + rule.folder_path for _, rule in matched))
    if not paths:
        return moves
    resolved = dict(zip(paths, bridge.resolve_folders(paths, create=True), strict=True))
    entries: list[MoveEntry] = []
    movable: list[tuple[MailSummary, Rule]] = []
    unresolved: dict[tuple[tuple[str, ...], int], ItemError | None] = {}
    for mail, rule in matched:
        path = cfg.target_root + rule.folder_path
        target = resolved[path]
        if isinstance(target, str):
            entries.append(MoveEntry(entry_id=mail["entry_id"], folder_id=target))
            movable.append((mail, rule))
        else:
            moves.failed.append(mail)
            unresolved[path, rule.id] = target
    for (path, rule_id), target in unresolved.items():
        reason = "not found" if target is None else target["error"]
        logger.warning("cannot resolve target %s for rule %d: %s", "/".join(path), rule_id, reason)
    outcomes: dict[str, str | ItemError] = {}
    for batch in batched(entries, BATCH_SIZE):
        outcomes.update(bridge.move(list(batch)))
    for mail, rule in movable:
        outcome = outcomes[mail["entry_id"]]
        if isinstance(outcome, str):
            moves.done.append(mail)
            key = "/".join(cfg.target_root + rule.folder_path) + f"#{rule.id}"
            moves.counts[key] = moves.counts.get(key, 0) + 1
        else:
            logger.warning("cannot move mail %s: %s", mail["entry_id"], outcome["error"])
            moves.failed.append(mail)
    return moves


def _ms(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() * 1000)


def poll_once(
    bridge: Bridge,
    rules: Sequence[Rule],
    cfg: Config,
    source_folder_id: str,
    state: State,
    now: Callable[[], datetime],
) -> State:
    """Sort the source folder's new mail, save the new state and return it.

    A mail whose details, target folder or move failed is left out of the state, so a later
    poll tries it again.
    """
    t0 = now()
    mails = bridge.list_new(source_folder_id, since_utc(state, cfg.overlap_s))
    t1 = now()
    new = [mail for mail in mails if mail["entry_id"] not in state.seen]
    decisions = _decide(bridge, rules, new)
    t2 = now()
    moves = _move_matched(bridge, cfg, decisions.matched)
    t3 = now()
    unrecorded = [*decisions.failed, *moves.failed]
    recorded = {
        mail["entry_id"]: mail["received_utc"] for mail in [*decisions.unmatched, *moves.done]
    }
    oldest = min((mail["received_utc"] for mail in unrecorded), default=None)
    saved = advance(state, recorded, oldest, cfg.overlap_s)
    save_state(cfg.state_file, saved)
    logger.info(
        "poll scanned=%d new=%d details_fetched=%d moved=%s errors=%d"
        " list_ms=%d details_ms=%d move_ms=%d elapsed_ms=%d",
        len(mails),
        len(new),
        decisions.details_fetched,
        moves.counts,
        len(unrecorded),
        _ms(t0, t1),
        _ms(t1, t2),
        _ms(t2, t3),
        _ms(t0, now()),
    )
    return saved
