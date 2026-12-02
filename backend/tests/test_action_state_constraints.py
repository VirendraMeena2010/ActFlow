"""State-machine regression tests for the controlled action lifecycle.

The database check constraints are the last line of defence for proposal state
transitions: a transition the service performs must be representable, and an
incoherent combination must be rejected. These tests exercise the model's real
``CheckConstraint`` expressions against SQLite, which enforces the same
standard-SQL comparisons, so the lifecycle is verified without a PostgreSQL
server. (The constraints were previously self-contradictory: approving or
executing a proposal could not be persisted at all.)
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from app.db.models.action import ActionProposal

MOMENT = datetime(2026, 1, 1, tzinfo=UTC)

# (status, has approval metadata, has a completion timestamp) for every state
# :class:`app.services.action_execution.ActionExecutionService` can persist.
LIFECYCLE_STATES = [
    ("pending", False, False),
    ("approved", True, False),
    ("executing", True, False),
    ("completed", True, True),
    ("failed", True, True),
    ("uncertain", True, True),
    ("rejected", False, False),
    ("expired", False, False),
]

# States the service never produces and the database must refuse.
INCOHERENT_STATES = [
    ("approved", False, False),  # approved without an approver
    ("pending", True, False),  # approval metadata before approval
    ("executing", True, True),  # executing already marked executed
    ("completed", True, False),  # completed without a completion timestamp
    ("pending", False, True),  # completion timestamp without execution
    ("failed", False, True),  # executed outcome without an approver
]


def _lifecycle_table() -> sa.Table:
    """Rebuild the proposal lifecycle columns with the model's constraints."""
    table = sa.Table(
        "action_proposals_lifecycle",
        sa.MetaData(),
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
    )
    for constraint in ActionProposal.__table__.constraints:
        if isinstance(constraint, sa.CheckConstraint):
            table.append_constraint(sa.CheckConstraint(constraint.sqltext, name=constraint.name))
    return table


@pytest.fixture(scope="module")
def engine() -> sa.Engine:
    engine = sa.create_engine("sqlite://")
    _lifecycle_table().create(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _insert(engine: sa.Engine, *, status: str, approved: bool, executed: bool) -> None:
    with engine.begin() as connection:
        connection.execute(
            _lifecycle_table().insert().values(
                status=status,
                approved_by="user-id" if approved else None,
                approved_at=MOMENT if approved else None,
                executed_at=MOMENT if executed else None,
            )
        )


@pytest.mark.parametrize(("status", "approved", "executed"), LIFECYCLE_STATES)
def test_documented_lifecycle_states_are_accepted(
    engine: sa.Engine, status: str, approved: bool, executed: bool
) -> None:
    _insert(engine, status=status, approved=approved, executed=executed)


@pytest.mark.parametrize(("status", "approved", "executed"), INCOHERENT_STATES)
def test_incoherent_lifecycle_states_are_rejected(
    engine: sa.Engine, status: str, approved: bool, executed: bool
) -> None:
    with pytest.raises(sa.exc.IntegrityError):
        _insert(engine, status=status, approved=approved, executed=executed)


def test_execution_idempotency_key_is_unique() -> None:
    index = next(
        item
        for item in ActionProposal.metadata.tables["action_executions"].indexes
        if item.name == "uq_action_executions_idempotency_key"
    )
    assert index.unique
    assert [column.name for column in index.columns] == ["idempotency_key"]
