"""Bitemporal clocks and as-of queries over relation records (B2 §1.3).

Two query modes, formally distinct (documented and tested):

1. **"The world at T"** — :func:`world_at`: records whose world-validity
   interval contains T (``valid_from <= T < valid_to``; null ends are open).
   Rebuilds the real state (exposure on 2026-04-18 17:35).
2. **"What was known at T"** — :func:`known_at`: the latest revision of each
   relation whose ``inserted_at <= T``. Serves replayed (PIT) decisions.
3. **The PIT decision set** — :func:`pit_at`: the intersection used by the
   decision engine — *the state of the world as it could be known*. This is
   the INV-PIT invariant of the cross review: *changing the future, or a
   revision published after ``as_of``, never changes a past decision*.

On-chain, the PIT clock is the block: a fact anchored in ``ChainRef`` is
replayable exactly (block monotonicity gives PIT by construction). The
``ts_published`` clock of documents (B2 §1.3) belongs to the document object
of the extraction pipeline (W2) and is not modelled here.

Standard library only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Iterable, Optional, Tuple, Union

from orvyren.graph.record import RelationRecord, parse_ts

__all__ = ["AsOf", "PitViolation", "pit_violations", "world_at", "known_at",
           "pit_at"]

#: An as-of moment: ISO-8601 text or datetime (naive = UTC).
AsOf = Union[str, datetime]


def _t(value: AsOf) -> datetime:
    """Normalise an as-of moment to an aware UTC datetime."""
    if isinstance(value, str):
        return parse_ts(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _covers(record: RelationRecord, moment: datetime) -> bool:
    """True when ``moment`` is inside [valid_from, valid_to) (null = open)."""
    if record.valid_from is not None and parse_ts(record.valid_from) > moment:
        return False
    if record.valid_to is not None and moment >= parse_ts(record.valid_to):
        return False
    return True


def _latest_known(records: Iterable[RelationRecord],
                  moment: datetime) -> Tuple[RelationRecord, ...]:
    """Latest revision of each relation whose inserted_at <= moment."""
    latest = {}
    for record in records:
        if parse_ts(record.inserted_at) > moment:
            continue
        current = latest.get(record.relation_id)
        if current is None or record.revision > current.revision:
            latest[record.relation_id] = record
    return tuple(latest[key] for key in sorted(latest))


def world_at(records: Iterable[RelationRecord],
             as_of: AsOf) -> Tuple[RelationRecord, ...]:
    """Mode 1 — "the world at T": every revision valid at T."""
    moment = _t(as_of)
    return tuple(r for r in records if _covers(r, moment))


def known_at(records: Iterable[RelationRecord],
             as_of: AsOf) -> Tuple[RelationRecord, ...]:
    """Mode 2 — "what was known at T": latest revision known at T."""
    return _latest_known(records, _t(as_of))


def pit_at(records: Iterable[RelationRecord],
           as_of: AsOf) -> Tuple[RelationRecord, ...]:
    """Mode 3 — PIT decision set: state of the world as knowable at T.

    The intersection (B2 §1.3 SQL): latest revision known at T, then the
    world-validity filter. INV-PIT holds by construction: records inserted
    after T, and revisions published after T, are invisible at T.
    """
    moment = _t(as_of)
    return tuple(r for r in _latest_known(records, moment) if _covers(r, moment))


class PitViolation(RuntimeError):
    """A decision input carries a system time later than the decision instant.

    Raised by the decision engine in strict mode (``run_case(..., strict_pit=True)``)
    so that INV-PIT can refuse a run instead of merely annotating it.
    """

    def __init__(self, details: Dict[str, object]) -> None:
        self.details = details
        super().__init__(
            "INV-PIT violated: %s row(s) of the decision input were retrieved "
            "after the decision instant %s (max system time %s)"
            % (details.get("violating_rows"), details.get("as_of"),
               details.get("max_system_time")))


def pit_violations(entries: Iterable[Tuple[str, str]],
                   as_of: AsOf) -> Dict[str, object]:
    """INV-PIT audit of a decision input against its decision instant.

    ``entries`` is a sequence of ``(label, system_time)`` pairs — the label is
    whatever the caller slices by (here: the venue), ``system_time`` is the ISO
    time at which the row entered our knowledge (``retrieved_at`` for corpus
    observations, ``inserted_at`` for graph records). A row whose system time
    is **after** ``as_of`` is look-ahead: it could not have been known at the
    moment the decision claims to be taken.

    Returns a JSON-serialisable summary; ``clean`` is true when no row violates
    the invariant. Unparsable system times are counted but never treated as
    violations (a missing clock is not evidence of look-ahead).
    """
    moment = _t(as_of)
    per_label: Dict[str, int] = {}
    total = 0
    latest: Optional[datetime] = None
    latest_text: Optional[str] = None
    for label, system_time in entries:
        total += 1
        if not system_time:
            continue
        try:
            stamp = parse_ts(system_time)
        except (TypeError, ValueError):
            continue
        if latest is None or stamp > latest:
            latest, latest_text = stamp, system_time
        if stamp > moment:
            per_label[str(label)] = per_label.get(str(label), 0) + 1
    return {
        "as_of": moment.isoformat(),
        "rows": total,
        "violating_rows": sum(per_label.values()),
        "violating_labels": dict(sorted(per_label.items())),
        "max_system_time": latest_text,
        "clean": not per_label,
    }
