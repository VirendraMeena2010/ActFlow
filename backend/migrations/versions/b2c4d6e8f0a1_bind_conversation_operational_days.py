"""Bind Daily threads to employee-owned days in one stable workspace container.

No date/identity backfill or automatic assignment. Legacy ambiguous Daily threads
require an explicit association decision before this migration can be executed.
"""

from alembic import op

revision: str = "b2c4d6e8f0a1"
down_revision: str | None = "a1b3c5d7e9f0"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM conversations WHERE
            conversation_type NOT IN ('general', 'daily_user', 'daily_system')
            OR (conversation_type = 'general' AND daily_workspace_id IS NOT NULL)
            OR (conversation_type IN ('daily_user', 'daily_system')
                AND daily_workspace_id IS NULL)) THEN
            RAISE EXCEPTION 'Legacy Daily threads need explicit date association; no backfill';
        END IF;
        IF EXISTS (SELECT 1 FROM conversations c JOIN workspaces w ON w.id = c.workspace_id
                   WHERE c.organization_id <> w.organization_id) THEN
            RAISE EXCEPTION 'Conversation workspace/organization mismatch requires resolution';
        END IF;
        IF EXISTS (SELECT 1 FROM conversations c LEFT JOIN daily_workspaces d
                   ON d.id = c.daily_workspace_id AND d.organization_id = c.organization_id
                   AND d.workspace_id = c.workspace_id
                   AND (c.created_by IS NULL OR c.created_by = d.user_id)
                   WHERE c.daily_workspace_id IS NOT NULL AND d.id IS NULL) THEN
            RAISE EXCEPTION 'Daily conversation owner/scope mismatch requires resolution';
        END IF;
    END $$;
    """)
    op.drop_constraint(
        "fk_daily_workspaces_workspace_scope", "daily_workspaces", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_daily_workspaces_workspace_scope",
        "daily_workspaces",
        "workspaces",
        ["workspace_id", "organization_id"],
        ["id", "organization_id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_daily_workspaces_id_owner_scope",
        "daily_workspaces",
        ["id", "organization_id", "workspace_id", "user_id"],
    )
    op.create_unique_constraint(
        "uq_daily_workspaces_id_scope",
        "daily_workspaces",
        ["id", "organization_id", "workspace_id"],
    )
    op.create_foreign_key(
        "fk_conversations_workspace_scope",
        "conversations",
        "workspaces",
        ["workspace_id", "organization_id"],
        ["id", "organization_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_conversations_daily_owner_scope",
        "conversations",
        "daily_workspaces",
        ["daily_workspace_id", "organization_id", "workspace_id", "created_by"],
        ["id", "organization_id", "workspace_id", "user_id"],
    )
    # System threads have a nullable creator; their day scope must still be constrained.
    op.create_foreign_key(
        "fk_conversations_daily_scope",
        "conversations",
        "daily_workspaces",
        ["daily_workspace_id", "organization_id", "workspace_id"],
        ["id", "organization_id", "workspace_id"],
    )
    op.create_check_constraint(
        "ck_conversations_environment_day",
        "conversations",
        "(conversation_type = 'general' AND daily_workspace_id IS NULL) OR "
        "(conversation_type IN ('daily_user', 'daily_system') AND daily_workspace_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM daily_workspaces d JOIN workspaces w ON w.id = d.workspace_id
                   WHERE d.workspace_type <> w.workspace_type) THEN
            RAISE EXCEPTION 'Unified workspace days need an explicit rollback strategy';
        END IF;
    END $$;
    """)
    op.drop_constraint("ck_conversations_environment_day", "conversations", type_="check")
    op.drop_constraint("fk_conversations_daily_owner_scope", "conversations", type_="foreignkey")
    op.drop_constraint("fk_conversations_daily_scope", "conversations", type_="foreignkey")
    op.drop_constraint("fk_conversations_workspace_scope", "conversations", type_="foreignkey")
    op.drop_constraint("uq_daily_workspaces_id_owner_scope", "daily_workspaces", type_="unique")
    op.drop_constraint("uq_daily_workspaces_id_scope", "daily_workspaces", type_="unique")
    op.drop_constraint(
        "fk_daily_workspaces_workspace_scope", "daily_workspaces", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_daily_workspaces_workspace_scope",
        "daily_workspaces",
        "workspaces",
        ["workspace_id", "organization_id", "workspace_type"],
        ["id", "organization_id", "workspace_type"],
        ondelete="CASCADE",
    )
