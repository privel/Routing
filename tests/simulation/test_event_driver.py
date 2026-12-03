from src.application.events import ClosureEventDriver
from src.domain.models import ClosureEvent


def test_event_driver_applies_same_minute_event_with_tolerance() -> None:
    driver = ClosureEventDriver(
        (
            ClosureEvent(0.0000000005, ("edge-a",)),
            ClosureEvent(2.0, ("edge-b",)),
        )
    )

    closed, due = driver.apply_due(0.0, frozenset())

    assert closed == frozenset({"edge-a"})
    assert tuple(event.edge_ids for event in due) == (("edge-a",),)
    assert driver.next_minute() == 2.0


def test_event_driver_accumulates_closures() -> None:
    driver = ClosureEventDriver(
        (
            ClosureEvent(1.0, ("edge-a",)),
            ClosureEvent(2.0, ("edge-b",)),
        )
    )

    closed, _ = driver.apply_due(1.0, frozenset())
    closed, _ = driver.apply_due(2.0, closed)

    assert closed == frozenset({"edge-a", "edge-b"})
    assert driver.next_minute() is None
