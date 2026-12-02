"""Scheduled workflow definitions for ActFlow operational routines.

Defines Morning Briefing, Meeting Preparation, End-of-Day Review, and Weekly
Retrospective workflows. Each definition specifies inputs, outputs, schedule
expression, context sources, and orchestration steps. Workflow definitions are
data structures that can be executed offline without a scheduler; actual
scheduled execution requires ARQ/Redis infrastructure and is not part of this
module.

All workflows are timezone-aware and operational-date-aware. No workflow state
is persisted here; callers are responsible for idempotency and duplicate
prevention.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class WorkflowName:
    """Workflow name constants."""

    MORNING_BRIEFING = "morning_briefing"
    MEETING_PREPARATION = "meeting_preparation"
    END_OF_DAY_REVIEW = "end_of_day_review"
    WEEKLY_RETROSPECTIVE = "weekly_retrospective"


ALL_WORKFLOW_NAMES = (
    WorkflowName.MORNING_BRIEFING,
    WorkflowName.MEETING_PREPARATION,
    WorkflowName.END_OF_DAY_REVIEW,
    WorkflowName.WEEKLY_RETROSPECTIVE,
)


@dataclass(frozen=True)
class WorkflowInput:
    """A named input for a workflow definition."""

    name: str
    description: str
    required: bool
    default: Any = None


@dataclass(frozen=True)
class WorkflowOutput:
    """A named output produced by a workflow definition."""

    name: str
    description: str


@dataclass(frozen=True)
class WorkflowStep:
    """A single orchestration step in a workflow definition."""

    name: str
    description: str
    depends_on: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class WorkflowDefinition:
    """A complete scheduled workflow definition.

    Attributes:
        name: Unique workflow name constant.
        display_name: Human-readable display name.
        description: What the workflow does.
        cron_expression: Standard 5-field cron expression for scheduling.
        inputs: Required and optional inputs the workflow accepts.
        outputs: Outputs the workflow produces.
        steps: Ordered orchestration steps with dependencies.
        context_sources: Data sources the workflow reads (tasks, commitments,
            calendar, email, memory).
        operational_date_required: Whether an operational date is required.
        timezone_required: Whether a workspace timezone is required.
    """

    name: str
    display_name: str
    description: str
    cron_expression: str
    inputs: tuple[WorkflowInput, ...]
    outputs: tuple[WorkflowOutput, ...]
    steps: tuple[WorkflowStep, ...]
    context_sources: tuple[str, ...]
    operational_date_required: bool = True
    timezone_required: bool = True


def _morning_briefing() -> WorkflowDefinition:
    """Morning Briefing: daily summary of today's tasks, commitments, calendar,
    and priority emails."""
    return WorkflowDefinition(
        name=WorkflowName.MORNING_BRIEFING,
        display_name="Morning Briefing",
        description=(
            "Daily summary of today's tasks, commitments, calendar events, "
            "and priority emails requiring founder attention."
        ),
        cron_expression="0 8 * * *",
        inputs=(
            WorkflowInput(
                "operational_date",
                "The operational date (today by default).",
                required=True,
                default=None,
            ),
            WorkflowInput(
                "timezone",
                "Workspace timezone for day boundaries.",
                required=True,
                default=None,
            ),
        ),
        outputs=(
            WorkflowOutput("summary", "Markdown briefing summary."),
            WorkflowOutput("tasks_today", "Tasks due today."),
            WorkflowOutput("commitments_today", "Commitments due today."),
            WorkflowOutput("calendar_today", "Calendar events today."),
            WorkflowOutput("priority_emails", "Emails requiring founder action."),
        ),
        steps=(
            WorkflowStep("fetch_tasks_today", "Retrieve today's tasks."),
            WorkflowStep(
                "fetch_commitments_today", "Retrieve today's commitments."
            ),
            WorkflowStep(
                "fetch_calendar_events", "Retrieve today's calendar events.",
            ),
            WorkflowStep(
                "fetch_priority_emails", "Retrieve emails requiring action.",
                depends_on=("fetch_tasks_today",),
            ),
            WorkflowStep(
                "assemble_briefing",
                "Assemble the markdown briefing summary.",
                depends_on=(
                    "fetch_tasks_today",
                    "fetch_commitments_today",
                    "fetch_calendar_events",
                    "fetch_priority_emails",
                ),
            ),
        ),
        context_sources=("tasks", "commitments", "calendar", "email"),
        operational_date_required=True,
        timezone_required=True,
    )


def _meeting_preparation() -> WorkflowDefinition:
    """Meeting Preparation: assembles context for upcoming meetings."""
    return WorkflowDefinition(
        name=WorkflowName.MEETING_PREPARATION,
        display_name="Meeting Preparation",
        description=(
            "Assembles meeting context from calendar events, related emails, "
            "tasks, commitments, and business memory for upcoming meetings."
        ),
        cron_expression="0 7 * * *",
        inputs=(
            WorkflowInput(
                "operational_date",
                "The operational date for meeting context.",
                required=True,
                default=None,
            ),
            WorkflowInput(
                "timezone",
                "Workspace timezone for day boundaries.",
                required=True,
                default=None,
            ),
            WorkflowInput(
                "meeting_id",
                "Optional specific meeting to prepare for.",
                required=False,
                default=None,
            ),
        ),
        outputs=(
            WorkflowOutput("meeting_context", "Assembled meeting context."),
            WorkflowOutput("related_emails", "Emails related to meeting topics."),
            WorkflowOutput("related_tasks", "Tasks related to meeting agenda."),
            WorkflowOutput(
                "related_commitments", "Commitments relevant to the meeting."
            ),
            WorkflowOutput(
                "business_memory", "Relevant business memory records."
            ),
        ),
        steps=(
            WorkflowStep("fetch_calendar_events", "Retrieve calendar events."),
            WorkflowStep(
                "fetch_related_emails",
                "Retrieve emails related to meeting topics.",
                depends_on=("fetch_calendar_events",),
            ),
            WorkflowStep(
                "fetch_related_tasks",
                "Retrieve tasks related to meeting agenda.",
                depends_on=("fetch_calendar_events",),
            ),
            WorkflowStep(
                "fetch_related_commitments",
                "Retrieve commitments relevant to the meeting.",
                depends_on=("fetch_calendar_events",),
            ),
            WorkflowStep(
                "fetch_business_memory",
                "Retrieve relevant business memory records.",
                depends_on=("fetch_calendar_events",),
            ),
            WorkflowStep(
                "assemble_meeting_context",
                "Assemble the meeting preparation context.",
                depends_on=(
                    "fetch_calendar_events",
                    "fetch_related_emails",
                    "fetch_related_tasks",
                    "fetch_related_commitments",
                    "fetch_business_memory",
                ),
            ),
        ),
        context_sources=("calendar", "email", "tasks", "commitments", "memory"),
        operational_date_required=True,
        timezone_required=True,
    )


def _end_of_day_review() -> WorkflowDefinition:
    """End-of-Day Review: summarizes completed work and carries over open items."""
    return WorkflowDefinition(
        name=WorkflowName.END_OF_DAY_REVIEW,
        display_name="End-of-Day Review",
        description=(
            "Summarizes completed work, identifies overdue items, and carries "
            "forward open tasks and commitments to the next operational day."
        ),
        cron_expression="0 17 * * *",
        inputs=(
            WorkflowInput(
                "operational_date",
                "The operational date being reviewed.",
                required=True,
                default=None,
            ),
            WorkflowInput(
                "timezone",
                "Workspace timezone for day boundaries.",
                required=True,
                default=None,
            ),
        ),
        outputs=(
            WorkflowOutput("summary", "Markdown end-of-day summary."),
            WorkflowOutput("completed_today", "Tasks and commitments completed today."),
            WorkflowOutput("overdue_items", "Overdue tasks and commitments."),
            WorkflowOutput("carry_forward", "Items to carry to the next day."),
            WorkflowOutput("new_priorities", "New priorities identified."),
        ),
        steps=(
            WorkflowStep("fetch_completed_today", "Retrieve completed work."),
            WorkflowStep(
                "fetch_overdue_items", "Retrieve overdue tasks and commitments."
            ),
            WorkflowStep(
                "identify_carry_forward",
                "Identify items to carry forward.",
                depends_on=("fetch_completed_today", "fetch_overdue_items"),
            ),
            WorkflowStep(
                "identify_new_priorities",
                "Identify new priorities for tomorrow.",
                depends_on=("fetch_overdue_items",),
            ),
            WorkflowStep(
                "assemble_review",
                "Assemble the end-of-day review summary.",
                depends_on=(
                    "fetch_completed_today",
                    "fetch_overdue_items",
                    "identify_carry_forward",
                    "identify_new_priorities",
                ),
            ),
        ),
        context_sources=("tasks", "commitments", "memory"),
        operational_date_required=True,
        timezone_required=True,
    )


def _weekly_retrospective() -> WorkflowDefinition:
    """Weekly Retrospective: reviews the week's work and plans improvements."""
    return WorkflowDefinition(
        name=WorkflowName.WEEKLY_RETROSPECTIVE,
        display_name="Weekly Retrospective",
        description=(
            "Reviews the past week's completed work, identifies patterns in "
            "overdue items, and plans process improvements for the coming week."
        ),
        cron_expression="0 16 * * 5",
        inputs=(
            WorkflowInput(
                "operational_date",
                "The end of the week being reviewed.",
                required=True,
                default=None,
            ),
            WorkflowInput(
                "timezone",
                "Workspace timezone for day boundaries.",
                required=True,
                default=None,
            ),
        ),
        outputs=(
            WorkflowOutput("summary", "Markdown weekly retrospective summary."),
            WorkflowOutput("completed_this_week", "Work completed this week."),
            WorkflowOutput("overdue_patterns", "Patterns in overdue items."),
            WorkflowOutput("process_improvements", "Identified process improvements."),
            WorkflowOutput("next_week_focus", "Focus areas for next week."),
        ),
        steps=(
            WorkflowStep("fetch_week_completed", "Retrieve this week's completed work."),
            WorkflowStep(
                "fetch_week_overdue", "Retrieve this week's overdue items."
            ),
            WorkflowStep(
                "analyze_overdue_patterns",
                "Analyze patterns in overdue items.",
                depends_on=("fetch_week_overdue",),
            ),
            WorkflowStep(
                "identify_improvements",
                "Identify process improvements.",
                depends_on=("analyze_overdue_patterns",),
            ),
            WorkflowStep(
                "determine_next_week_focus",
                "Determine next week focus areas.",
                depends_on=("fetch_week_completed", "identify_improvements"),
            ),
            WorkflowStep(
                "assemble_retrospective",
                "Assemble the weekly retrospective.",
                depends_on=(
                    "fetch_week_completed",
                    "fetch_week_overdue",
                    "analyze_overdue_patterns",
                    "identify_improvements",
                    "determine_next_week_focus",
                ),
            ),
        ),
        context_sources=("tasks", "commitments", "memory"),
        operational_date_required=True,
        timezone_required=True,
    )


# Module-level registry of all workflow definitions.
_default_registry: dict[str, WorkflowDefinition] | None = None


def default_registry() -> dict[str, WorkflowDefinition]:
    """Return the module-level default workflow registry.

    Registers all four scheduled workflows: Morning Briefing, Meeting
    Preparation, End-of-Day Review, and Weekly Retrospective.
    """
    global _default_registry
    if _default_registry is None:
        _default_registry = {
            WorkflowName.MORNING_BRIEFING: _morning_briefing(),
            WorkflowName.MEETING_PREPARATION: _meeting_preparation(),
            WorkflowName.END_OF_DAY_REVIEW: _end_of_day_review(),
            WorkflowName.WEEKLY_RETROSPECTIVE: _weekly_retrospective(),
        }
    return _default_registry


def get_workflow(name: str) -> WorkflowDefinition | None:
    """Look up a workflow definition by name."""
    return default_registry().get(name)


def list_workflows() -> tuple[WorkflowDefinition, ...]:
    """Return all registered workflow definitions."""
    return tuple(default_registry().values())


def validate_cron_expression(expression: str) -> bool:
    """Validate a cron expression format (5 fields).

    Returns True if the expression has exactly 5 whitespace-separated fields.
    Does not validate field ranges or syntax beyond field count.
    """
    if not expression or not isinstance(expression, str):
        return False
    fields = expression.split()
    return len(fields) == 5


def workflow_step_dependencies_satisfied(
    steps: tuple[WorkflowStep, ...],
    completed: frozenset[str],
) -> tuple[WorkflowStep, ...]:
    """Return steps whose dependencies are all in the completed set.

    Used by workflow orchestrators to determine which steps are ready to run.
    Steps with no dependencies are always ready.
    """
    return tuple(
        step
        for step in steps
        if not step.depends_on or completed.issuperset(step.depends_on)
    )


__all__ = [
    "WorkflowName",
    "ALL_WORKFLOW_NAMES",
    "WorkflowInput",
    "WorkflowOutput",
    "WorkflowStep",
    "WorkflowDefinition",
    "default_registry",
    "get_workflow",
    "list_workflows",
    "validate_cron_expression",
    "workflow_step_dependencies_satisfied",
    "_morning_briefing",
    "_meeting_preparation",
    "_end_of_day_review",
    "_weekly_retrospective",
]
