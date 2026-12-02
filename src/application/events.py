"""Closure event clock for the simulation."""

from __future__ import annotations

from collections.abc import Iterable

from src.domain.models import ClosureEvent


EPSILON = 1e-9


class ClosureEventDriver:
    def __init__(self, events: Iterable[ClosureEvent]) -> None:
        self.events = tuple(sorted(events, key=lambda event: event.at_minute))

    def apply_due(
        self,
        minute: float,
        closed_edge_ids: frozenset[str],
    ) -> tuple[frozenset[str], tuple[ClosureEvent, ...]]:
        due = tuple(
            event
            for event in self.events
            if event.at_minute <= minute + EPSILON
        )
        if due:
            remaining = tuple(event for event in self.events if event not in due)
            self.events = remaining
            closed = set(closed_edge_ids)
            for event in due:
                closed.update(event.edge_ids)
            return frozenset(closed), due
        return closed_edge_ids, ()

    def next_minute(self) -> float | None:
        return self.events[0].at_minute if self.events else None
