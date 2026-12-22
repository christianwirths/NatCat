"""Deprecated containers for event- and year-level financial results.

:class:`EventResult` and :class:`YearResult` predate the loss engine. They were
never wired into the pipeline: nothing in natcat produces one, and their
gross/ceded split describes a reinsurance structure natcat does not model yet.
Both are superseded and will be **removed in natcat 0.3**:

* per-event losses live in
  :attr:`SimulationResults.events <natcat.loss.SimulationResults.events>`, one
  row per event with ``ground_up`` and ``gross``;
* the detail behind one event is a
  :class:`~natcat.loss.LossResult`, which carries per-location, per-coverage
  ground-up and gross loss and can stream itself to an event loss table;
* per-year aggregates are
  :attr:`SimulationResults.annual_losses <natcat.loss.SimulationResults.annual_losses>`
  and
  :attr:`~natcat.loss.SimulationResults.max_event_losses`.

Instantiating either class emits a :exc:`DeprecationWarning`. A treaty layer on
top of the event loss table will take over the ceded/retained question.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any

__all__ = ["EventResult", "YearResult"]

_REMOVED_IN = "0.3"


def _warn(name: str, replacement: str) -> None:
    """Emit the one-release deprecation warning for a legacy result container."""
    warnings.warn(
        f"{name} is deprecated and will be removed in natcat {_REMOVED_IN}; use "
        f"{replacement} instead.",
        DeprecationWarning,
        stacklevel=4,  # _warn -> __post_init__ -> generated __init__ -> caller
    )


@dataclass
class EventResult:
    """Loss outcome of a single modelled event.

    .. deprecated:: 0.2
        Superseded by a row of
        :attr:`SimulationResults.events <natcat.loss.SimulationResults.events>`
        and by :class:`~natcat.loss.LossResult`. Removed in natcat 0.3.

    Attributes
    ----------
    storm_id : str
        Identifier of the event.
    year : int
        Simulated year the event belongs to.
    gross_loss : float
        Ground-up loss before any reinsurance structure.
    ceded_loss : float
        Portion recovered from reinsurance.
    details : dict
        Free-form extras, e.g. the layer that responded.

    Warns
    -----
    DeprecationWarning
        Always, on instantiation.
    """

    storm_id: str
    year: int
    gross_loss: float
    ceded_loss: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _warn("EventResult", "SimulationResults.events / natcat.loss.LossResult")

    @property
    def retained_loss(self) -> float:
        """Loss retained after cession."""
        return self.gross_loss - self.ceded_loss


@dataclass
class YearResult:
    """Aggregate outcome of one simulated year.

    .. deprecated:: 0.2
        Superseded by
        :attr:`SimulationResults.annual_losses <natcat.loss.SimulationResults.annual_losses>`
        and :attr:`~natcat.loss.SimulationResults.max_event_losses`. Removed in
        natcat 0.3.

    Attributes
    ----------
    year : int
        Simulated year index.
    events : list of EventResult
        Contributing events, in no particular order.

    Warns
    -----
    DeprecationWarning
        Always, on instantiation.
    """

    year: int
    events: list[EventResult] = field(default_factory=list)

    def __post_init__(self) -> None:
        _warn("YearResult", "SimulationResults.annual_losses / max_event_losses")

    @property
    def aggregate_loss(self) -> float:
        """Sum of the gross losses of all events in the year."""
        return float(sum(event.gross_loss for event in self.events))

    @property
    def max_event_loss(self) -> float:
        """Largest single-event gross loss, or ``0`` for an event-free year."""
        return float(max((event.gross_loss for event in self.events), default=0.0))
