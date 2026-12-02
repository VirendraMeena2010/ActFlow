"""Unit tests for scheduled workflow definitions.

Deterministic data structures; no database, scheduler, or external service
required. Actual scheduled execution requires ARQ/Redis and is not tested here.
"""

from __future__ import annotations

import pytest

from app.services.scheduled_workflows import (
    ALL_WORKFLOW_NAMES,
    WorkflowInput,
    WorkflowName,
    WorkflowOutput,
    WorkflowStep,
    default_registry,
    get_workflow,
    list_workflows,
    validate_cron_expression,
    workflow_step_dependencies_satisfied,
)


class TestWorkflowDefinitions:
    def test_all_four_workflows_registered(self):
        registry = default_registry()
        assert len(registry) == 4
        for name in ALL_WORKFLOW_NAMES:
            assert name in registry

    def test_morning_briefing_definition(self):
        wf = get_workflow(WorkflowName.MORNING_BRIEFING)
        assert wf is not None
        assert wf.name == WorkflowName.MORNING_BRIEFING
        assert wf.display_name == "Morning Briefing"
        assert "morning" in wf.display_name.lower()
        assert validate_cron_expression(wf.cron_expression)
        assert wf.operational_date_required is True
        assert wf.timezone_required is True
        assert "tasks" in wf.context_sources
        assert "calendar" in wf.context_sources
        assert "email" in wf.context_sources

    def test_meeting_preparation_definition(self):
        wf = get_workflow(WorkflowName.MEETING_PREPARATION)
        assert wf is not None
        assert wf.name == WorkflowName.MEETING_PREPARATION
        assert wf.display_name == "Meeting Preparation"
        assert validate_cron_expression(wf.cron_expression)
        assert wf.operational_date_required is True
        assert wf.timezone_required is True
        assert "calendar" in wf.context_sources
        assert "email" in wf.context_sources
        assert "tasks" in wf.context_sources
        assert "commitments" in wf.context_sources
        assert "memory" in wf.context_sources

    def test_end_of_day_review_definition(self):
        wf = get_workflow(WorkflowName.END_OF_DAY_REVIEW)
        assert wf is not None
        assert wf.name == WorkflowName.END_OF_DAY_REVIEW
        assert wf.display_name == "End-of-Day Review"
        assert validate_cron_expression(wf.cron_expression)
        assert wf.operational_date_required is True
        assert wf.timezone_required is True
        assert "tasks" in wf.context_sources
        assert "commitments" in wf.context_sources
        assert "memory" in wf.context_sources

    def test_weekly_retrospective_definition(self):
        wf = get_workflow(WorkflowName.WEEKLY_RETROSPECTIVE)
        assert wf is not None
        assert wf.name == WorkflowName.WEEKLY_RETROSPECTIVE
        assert wf.display_name == "Weekly Retrospective"
        assert validate_cron_expression(wf.cron_expression)
        assert wf.operational_date_required is True
        assert wf.timezone_required is True
        assert "tasks" in wf.context_sources
        assert "commitments" in wf.context_sources
        assert "memory" in wf.context_sources

    def test_list_workflows_returns_all(self):
        workflows = list_workflows()
        assert len(workflows) == 4
        names = {wf.name for wf in workflows}
        assert names == set(ALL_WORKFLOW_NAMES)

    def test_unknown_workflow_returns_none(self):
        assert get_workflow("nonexistent_workflow") is None


class TestWorkflowStepDependencies:
    def test_step_with_no_dependencies_is_ready(self):
        step = WorkflowStep("fetch_calendar", "Fetch calendar events")
        result = workflow_step_dependencies_satisfied((step,), frozenset())
        assert result == (step,)

    def test_step_with_all_dependencies_completed_is_ready(self):
        step_a = WorkflowStep("fetch_tasks", "Fetch tasks")
        step_b = WorkflowStep("assemble", "Assemble", depends_on=("fetch_tasks",))
        # Both steps are ready: step_a has no deps, step_b's dep is completed
        result = workflow_step_dependencies_satisfied(
            (step_a, step_b), frozenset({"fetch_tasks"})
        )
        assert set(result) == {step_a, step_b}

    def test_step_with_missing_dependency_is_not_ready(self):
        step_a = WorkflowStep("fetch_tasks", "Fetch tasks")
        step_b = WorkflowStep("assemble", "Assemble", depends_on=("fetch_tasks",))
        result = workflow_step_dependencies_satisfied(
            (step_a, step_b), frozenset()
        )
        assert result == (step_a,)

    def test_step_with_partial_dependencies_is_not_ready(self):
        step_a = WorkflowStep("fetch_tasks", "Fetch tasks")
        step_b = WorkflowStep("fetch_calendar", "Fetch calendar")
        step_c = WorkflowStep("assemble", "Assemble", depends_on=("fetch_tasks", "fetch_calendar"))
        result = workflow_step_dependencies_satisfied(
            (step_a, step_b, step_c), frozenset({"fetch_tasks"})
        )
        assert result == (step_a, step_b)


class TestWorkflowInputsAndOutputs:
    def test_workflow_input_fields(self):
        inp = WorkflowInput("operational_date", "The operational date.", True, None)
        assert inp.name == "operational_date"
        assert inp.description == "The operational date."
        assert inp.required is True
        assert inp.default is None

    def test_workflow_output_fields(self):
        out = WorkflowOutput("summary", "Markdown briefing summary.")
        assert out.name == "summary"
        assert out.description == "Markdown briefing summary."

    def test_workflow_definition_is_frozen(self):
        wf = get_workflow(WorkflowName.MORNING_BRIEFING)
        assert wf is not None
        # Dataclass is frozen; attempts to modify should raise
        with pytest.raises(AttributeError):
            wf.name = "changed"


class TestCronValidation:
    def test_valid_cron_expressions(self):
        assert validate_cron_expression("0 8 * * *") is True
        assert validate_cron_expression("0 17 * * *") is True
        assert validate_cron_expression("0 16 * * 5") is True

    def test_invalid_cron_expressions(self):
        assert validate_cron_expression("") is False
        assert validate_cron_expression("0 8 * *") is False  # only 4 fields
        assert validate_cron_expression("0 8 * * * *") is False  # 6 fields
        assert validate_cron_expression("not a cron") is False  # 3 fields


class TestWorkflowTimestamps:
    def test_workflow_definitions_use_cron_times(self):
        wf = get_workflow(WorkflowName.MORNING_BRIEFING)
        assert wf is not None
        # 0 8 * * * = 8:00 AM daily
        assert wf.cron_expression == "0 8 * * *"

        wf = get_workflow(WorkflowName.END_OF_DAY_REVIEW)
        assert wf is not None
        # 0 17 * * * = 5:00 PM daily
        assert wf.cron_expression == "0 17 * * *"

        wf = get_workflow(WorkflowName.WEEKLY_RETROSPECTIVE)
        assert wf is not None
        # 0 16 * * 5 = 4:00 PM every Friday
        assert wf.cron_expression == "0 16 * * 5"
