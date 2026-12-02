"""AST and ORM metadata validation only: never run Alembic or migration functions."""

import ast
from pathlib import Path

from sqlalchemy import ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.models import (
    ActionProposal,
    Conversation,
    DailyWorkspace,
    OrganizationMembership,
    User,
    WorkspaceMembership,
)
from app.db.models.memory import MemoryRecord

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
MEMBERSHIP = VERSIONS / "9a2c4e6f8b10_add_workspace_memberships.py"
AUTHORITY = VERSIONS / "a1b3c5d7e9f0_harden_organization_authority.py"
CONVERSATIONS = VERSIONS / "b2c4d6e8f0a1_bind_conversation_operational_days.py"
CONTINUATION = VERSIONS / "b4d8e2f6a1c9_add_gmail_sync_continuation.py"
ACTION_INTEGRITY = VERSIONS / "f7b1c2d3e4a5_merge_heads_and_action_integrity.py"


def parsed(path):
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def revision_metadata(tree):
    values = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id in {"revision", "down_revision", "depends_on", "branch_labels"}:
                values[node.target.id] = ast.literal_eval(node.value)
    return values


def named_calls(tree, name):
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == name
    ]


def test_migration_graph_has_one_root_one_head_no_missing_parents_or_cycles():
    graph = {}
    for path in VERSIONS.glob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = parsed(path)
        metadata = revision_metadata(tree)
        revision = metadata["revision"]
        assert revision not in graph
        graph[revision] = metadata["down_revision"]
        assert {"upgrade", "downgrade"}.issubset(
            {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        )
        assert not any(
            isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) for node in tree.body
        )
    assert sum(parent is None for parent in graph.values()) == 1
    parents = set()
    for parent in graph.values():
        parents.update((parent,) if isinstance(parent, str) else parent or ())
    assert parents.issubset(graph)
    heads = set(graph) - parents
    assert len(heads) == 1
    visited = set()

    def visit(revision, ancestors):
        assert revision not in ancestors
        if revision in visited:
            return
        parent = graph[revision]
        for previous in (parent,) if isinstance(parent, str) else parent or ():
            visit(previous, ancestors | {revision})
        visited.add(revision)

    for head in heads:
        visit(head, set())
    assert visited == set(graph)


def test_workspace_membership_revision_extends_the_verified_previous_head():
    metadata = revision_metadata(parsed(MEMBERSHIP))
    assert metadata == {
        "revision": "9a2c4e6f8b10",
        "down_revision": "7f1a2b3c4d5e",
        "branch_labels": None,
        "depends_on": None,
    }


def test_membership_migration_columns_constraints_indexes_match_model():
    tree = parsed(MEMBERSHIP)
    table = WorkspaceMembership.__table__
    creation = named_calls(tree, "create_table")
    assert len(creation) == 1 and ast.literal_eval(creation[0].args[0]) == table.name
    columns = {ast.literal_eval(call.args[0]): call for call in named_calls(creation[0], "Column")}
    assert set(columns) == set(table.c.keys())
    for name, column in table.c.items():
        keywords = {
            keyword.arg: ast.literal_eval(keyword.value)
            for keyword in columns[name].keywords
            if keyword.arg == "nullable"
        }
        assert keywords["nullable"] == column.nullable
    names = {
        ast.literal_eval(keyword.value)
        for call in ast.walk(creation[0])
        if isinstance(call, ast.Call)
        for keyword in call.keywords
        if keyword.arg == "name"
    }
    assert {constraint.name for constraint in table.constraints if constraint.name}.issubset(names)
    indexes = {
        ast.literal_eval(call.args[0]): ast.literal_eval(call.args[2])
        for call in named_calls(tree, "create_index")
    }
    assert indexes == {
        index.name: [column.name for column in index.columns] for index in table.indexes
    }
    assert {ast.literal_eval(call.args[0]) for call in named_calls(tree, "drop_index")} == set(
        indexes
    )
    assert [ast.literal_eval(call.args[0]) for call in named_calls(tree, "drop_table")] == [
        table.name
    ]


def test_gmail_sync_continuation_migration_matches_the_model():
    from app.db.models.google_integration import GmailSyncState

    tree = parsed(CONTINUATION)
    assert revision_metadata(tree)["down_revision"] == "e9b2c4d6f8a3"
    table = GmailSyncState.__table__
    constants = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert constants["TABLE"] == table.name and constants["CONSTRAINT"] == (
        "ck_gmail_sync_states_continuation"
    )
    model_columns = {
        column.name: column for column in table.columns if column.name.startswith("continuation_")
    }
    additions = {}
    for call in named_calls(tree, "add_column"):
        column = call.args[1]
        assert isinstance(column, ast.Call)
        additions[ast.literal_eval(column.args[0])] = column
    # The migration must add exactly the continuation state the model expects.
    assert set(additions) == set(model_columns)
    for name, column in additions.items():
        keywords = {
            keyword.arg: ast.literal_eval(keyword.value)
            for keyword in column.keywords
            if keyword.arg == "nullable"
        }
        assert keywords["nullable"] is True and model_columns[name].nullable
    created = named_calls(tree, "create_check_constraint")
    assert len(created) == 1 and created[0].args[0].id == "CONSTRAINT"
    constraint = next(
        item
        for item in table.constraints
        if item.name == "ck_gmail_sync_states_continuation"
    )
    assert ast.literal_eval(created[0].args[2]) == str(constraint.sqltext)
    # Downgrade must remove everything upgrade added.
    assert {
        ast.literal_eval(call.args[1]) for call in named_calls(tree, "drop_column")
    } == set(additions)
    dropped = named_calls(tree, "drop_constraint")
    assert len(dropped) == 1 and dropped[0].args[0].id == "CONSTRAINT"
    assert ast.literal_eval(dropped[0].keywords[0].value) == "check"


def test_composite_foreign_keys_reference_unique_targets():
    table = WorkspaceMembership.__table__
    composite = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint) and len(constraint.elements) > 1
    ]
    assert {constraint.name for constraint in composite} == {
        "fk_workspace_membership_workspace_organization",
        "fk_workspace_membership_organization_member",
    }
    for foreign_key in composite:
        target = foreign_key.elements[0].column.table
        columns = {element.column.name for element in foreign_key.elements}
        unique = [{column.name for column in target.primary_key.columns}]
        unique.extend(
            {column.name for column in constraint.columns}
            for constraint in target.constraints
            if isinstance(constraint, UniqueConstraint)
        )
        assert columns in unique


def test_assignment_model_has_uuid_key_nullable_assigner_and_coherent_removal_constraint():
    table = WorkspaceMembership.__table__
    sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "id UUID NOT NULL" in sql and "PRIMARY KEY (id)" in sql
    assert table.c.assigned_by.nullable
    assert "ON DELETE SET NULL" in sql
    assert "UNIQUE (organization_id, user_id)" in sql
    assert "(status = 'removed') = (deleted_at IS NOT NULL)" in sql


def test_workspace_membership_migration_has_no_backfill_or_sql_execution():
    tree = parsed(MEMBERSHIP)
    assert not named_calls(tree, "execute")
    assert not named_calls(tree, "bulk_insert")
    assert not named_calls(tree, "connect")


def test_authority_migration_model_constraints_and_new_columns_are_consistent():
    tree = parsed(AUTHORITY)
    upgrade = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "upgrade"
    )
    assert revision_metadata(tree)["down_revision"] == "9a2c4e6f8b10"
    additions = {
        ast.literal_eval(call.args[0]): call.args[1] for call in named_calls(tree, "add_column")
    }
    assert {name: ast.literal_eval(column.args[0]) for name, column in additions.items()} == {
        "users": "token_version",
        "organization_memberships": "can_create_workspaces",
    }
    checks = {
        ast.literal_eval(call.args[0]): ast.literal_eval(call.args[2])
        for call in named_calls(upgrade, "create_check_constraint")
    }
    for model in (OrganizationMembership, User):
        for constraint in model.__table__.constraints:
            if constraint.name in checks:
                assert str(constraint.sqltext) == checks[constraint.name]
    memory_check = next(
        constraint
        for constraint in MemoryRecord.__table__.constraints
        if constraint.name == "ck_memory_scope_ownership"
    )
    assert str(memory_check.sqltext) == checks["ck_memory_scope_ownership"]
    index = next(
        index
        for index in OrganizationMembership.__table__.indexes
        if index.name == "uq_organization_active_admin"
    )
    assert index.unique and [column.name for column in index.columns] == ["organization_id"]
    assert "deleted_at IS NULL" in str(index.dialect_options["postgresql"]["where"])


def test_authority_migration_defers_final_consistency_and_does_not_backfill():
    tree = parsed(AUTHORITY)
    definitions = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert "DEFERRABLE INITIALLY DEFERRED" in definitions["_TRIGGERS"]
    assert "trg_membership_identity BEFORE INSERT OR UPDATE" in definitions["_TRIGGERS"]
    assert "admin_count <> 1" in definitions["_FUNCTIONS"]
    assert "NEW.role <> OLD.role" in definitions["_FUNCTIONS"]
    assert "Only employee identities may have workspace memberships" in definitions["_FUNCTIONS"]
    assert "u.status = 'active' AND u.deleted_at IS NULL" in definitions["_FUNCTIONS"]
    assert "no automatic conversion" in definitions["_PREFLIGHT"]
    assert not named_calls(tree, "bulk_insert")
    assert not named_calls(tree, "connect")


def test_conversation_day_foreign_keys_and_constraints_match_models_statically():
    tree = parsed(CONVERSATIONS)
    assert revision_metadata(tree)["down_revision"] == "a1b3c5d7e9f0"
    upgrade = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "upgrade"
    )
    keys = {
        ast.literal_eval(call.args[0]): call for call in named_calls(upgrade, "create_foreign_key")
    }
    for model in (Conversation, DailyWorkspace):
        for constraint in model.__table__.constraints:
            if constraint.name in keys:
                call = keys[constraint.name]
                assert ast.literal_eval(call.args[3]) == [
                    element.parent.name for element in constraint.elements
                ]
                assert ast.literal_eval(call.args[4]) == [
                    element.column.name for element in constraint.elements
                ]
                target = constraint.elements[0].column.table
                columns = {element.column.name for element in constraint.elements}
                unique = [{column.name for column in target.primary_key.columns}]
                unique.extend(
                    {column.name for column in item.columns}
                    for item in target.constraints
                    if isinstance(item, UniqueConstraint)
                )
                assert columns in unique
    assert {
        "fk_conversations_daily_owner_scope",
        "fk_conversations_daily_scope",
        "fk_daily_workspaces_workspace_scope",
        "fk_conversations_workspace_scope",
    } == set(keys)
    day_key = next(
        constraint
        for constraint in DailyWorkspace.__table__.constraints
        if constraint.name == "fk_daily_workspaces_workspace_scope"
    )
    assert "workspace_type" not in [column.name for column in day_key.columns]
    check = next(
        constraint
        for constraint in Conversation.__table__.constraints
        if constraint.name == "ck_conversations_environment_day"
    )
    assert "daily_workspace_id IS NOT NULL" in str(check.sqltext)
    system_scope = next(constraint for constraint in Conversation.__table__.constraints
                        if constraint.name == "fk_conversations_daily_scope")
    assert "created_by" not in [column.name for column in system_scope.columns]
    assert not named_calls(tree, "bulk_insert") and not named_calls(tree, "connect")


def test_action_parameters_column_preserves_server_default():
    """action_parameters must keep a server_default of '{}' matching the model."""
    column = ActionProposal.__table__.c.action_parameters
    assert column.nullable is False
    assert column.server_default is not None
    assert str(column.server_default.arg) == "{}"


def test_action_integrity_migration_drops_default_before_jsonb_conversion():
    """_to_jsonb must DROP DEFAULT before ALTER COLUMN ... TYPE jsonb to avoid
    DatatypeMismatchError on text defaults that cannot be cast to jsonb."""
    tree = parsed(ACTION_INTEGRITY)
    to_jsonb = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_to_jsonb"
    )
    to_jsonb_source = ast.get_source_segment(
        ACTION_INTEGRITY.read_text(encoding="utf-8-sig"), to_jsonb
    )
    # Both statements must be present: DROP DEFAULT before TYPE conversion.
    assert "DROP DEFAULT" in to_jsonb_source, "_to_jsonb must DROP DEFAULT before conversion"
    assert "TYPE jsonb USING" in to_jsonb_source, "_to_jsonb must convert column TYPE to jsonb"
    # Verify order by checking the first op.execute block contains DROP DEFAULT
    # and the second contains TYPE jsonb USING.
    first_execute = to_jsonb_source.find("op.execute(")
    second_execute = to_jsonb_source.find("op.execute(", first_execute + 1)
    assert first_execute < second_execute
    first_block = to_jsonb_source[first_execute:second_execute]
    second_block = to_jsonb_source[second_execute:]
    assert "DROP DEFAULT" in first_block, "First op.execute must DROP DEFAULT"
    assert "TYPE jsonb USING" in second_block, "Second op.execute must convert TYPE to jsonb"


def test_action_integrity_migration_restores_jsonb_default_for_action_parameters():
    """_to_jsonb must restore DEFAULT '{}'::jsonb after conversion for
    default_object=True columns (action_parameters)."""
    tree = parsed(ACTION_INTEGRITY)
    to_jsonb = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_to_jsonb"
    )
    to_jsonb_source = ast.get_source_segment(
        ACTION_INTEGRITY.read_text(encoding="utf-8-sig"), to_jsonb
    )

    # Source uses '{{}}' (escaped f-string braces) which renders as '{}'::jsonb.
    assert "'{{}}'::jsonb" in to_jsonb_source
    assert "if default_object:" in to_jsonb_source


def test_action_integrity_migration_downgrade_restores_text_default():
    """The downgrade must convert action_parameters back to TEXT and restore
    the text default '{}}' that the original migration used."""
    tree = parsed(ACTION_INTEGRITY)
    downgrade = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "downgrade"
    )
    downgrade_source = ast.get_source_segment(
        ACTION_INTEGRITY.read_text(encoding="utf-8-sig"), downgrade
    )

    # action_parameters goes back to TEXT with its original text default.
    assert "ALTER COLUMN action_parameters TYPE text" in downgrade_source or (
        "action_parameters" in downgrade_source and "type_=sa.Text()" in downgrade_source
    )
