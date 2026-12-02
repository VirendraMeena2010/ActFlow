"""Enforce separate identities and transactional organization/assignment authority.

No employee assignment, identity conversion, memory relabeling, or data backfill.
Legacy inconsistent records deliberately require an explicit operator decision.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "a1b3c5d7e9f0"
down_revision: str | None = "9a2c4e6f8b10"
branch_labels: str | None = None
depends_on: str | None = None

_PREFLIGHT = """
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM organization_memberships
        WHERE role NOT IN ('admin', 'member') OR status NOT IN ('active', 'inactive', 'removed')
           OR ((status = 'removed') <> (deleted_at IS NOT NULL))
    ) OR EXISTS (
        SELECT user_id FROM organization_memberships GROUP BY user_id
        HAVING count(DISTINCT role) > 1
    ) THEN
        RAISE EXCEPTION
            'Legacy memberships require explicit resolution; no automatic conversion';
    END IF;
    IF EXISTS (
        SELECT 1 FROM organizations o WHERE o.status = 'active' AND o.deleted_at IS NULL AND (
            SELECT count(*) FROM organization_memberships m JOIN users u ON u.id = m.user_id
            WHERE m.organization_id = o.id AND m.role = 'admin' AND m.status = 'active'
              AND m.deleted_at IS NULL AND u.status = 'active' AND u.deleted_at IS NULL
        ) <> 1
    ) THEN
        RAISE EXCEPTION 'Every active organization must already have exactly one active Admin';
    END IF;
    IF EXISTS (
        SELECT 1 FROM workspace_memberships w
        LEFT JOIN organization_memberships m
          ON m.organization_id = w.organization_id AND m.user_id = w.user_id
        LEFT JOIN users u ON u.id = w.user_id
        LEFT JOIN organizations o ON o.id = w.organization_id
        WHERE m.id IS NULL OR m.role <> 'member' OR (w.status = 'active' AND (
            m.status <> 'active' OR m.deleted_at IS NOT NULL OR u.status <> 'active'
            OR u.deleted_at IS NOT NULL OR o.status <> 'active' OR o.deleted_at IS NOT NULL
        ))
    ) THEN
        RAISE EXCEPTION 'Existing workspace assignments require explicit authority resolution';
    END IF;
END $$;
"""

_FUNCTIONS = """
CREATE FUNCTION actflow_verify_organization_admin(p_organization uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE admin_count bigint;
BEGIN
    PERFORM 1 FROM organizations WHERE id = p_organization FOR UPDATE;
    IF EXISTS (SELECT 1 FROM organizations WHERE id = p_organization
               AND status = 'active' AND deleted_at IS NULL) THEN
        SELECT count(*) INTO admin_count FROM organization_memberships m
        JOIN users u ON u.id = m.user_id
        WHERE m.organization_id = p_organization AND m.role = 'admin' AND m.status = 'active'
          AND m.deleted_at IS NULL AND u.status = 'active' AND u.deleted_at IS NULL;
        IF admin_count <> 1 THEN
            RAISE EXCEPTION 'An active organization requires exactly one active Admin'
                USING ERRCODE = '23514';
        END IF;
    END IF;
END $$;

CREATE FUNCTION actflow_verify_employee_assignment(p_assignment uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE assignment workspace_memberships%ROWTYPE;
BEGIN
    SELECT * INTO assignment FROM workspace_memberships WHERE id = p_assignment;
    IF NOT FOUND THEN RETURN; END IF;
    PERFORM 1 FROM users WHERE id = assignment.user_id FOR UPDATE;
    IF NOT EXISTS (
        SELECT 1 FROM organization_memberships
        WHERE organization_id = assignment.organization_id AND user_id = assignment.user_id
          AND role = 'member'
    ) OR EXISTS (
        SELECT 1 FROM organization_memberships
        WHERE user_id = assignment.user_id AND role <> 'member'
    ) THEN
        RAISE EXCEPTION 'Only employee identities may have workspace memberships'
            USING ERRCODE = '23514';
    END IF;
    IF assignment.status = 'active' AND NOT EXISTS (
        SELECT 1 FROM organization_memberships m
        JOIN organizations o ON o.id = m.organization_id JOIN users u ON u.id = m.user_id
        JOIN workspaces w ON w.id = assignment.workspace_id
                          AND w.organization_id = m.organization_id
        WHERE m.organization_id = assignment.organization_id AND m.user_id = assignment.user_id
          AND m.role = 'member' AND m.status = 'active' AND m.deleted_at IS NULL
          AND o.status = 'active' AND o.deleted_at IS NULL
          AND u.status = 'active' AND u.deleted_at IS NULL
          AND w.deleted_at IS NULL
    ) THEN
        RAISE EXCEPTION
            'Active workspace membership requires active employee and organization authority'
            USING ERRCODE = '23514';
    END IF;
END $$;

CREATE FUNCTION actflow_guard_member_identity() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (
        NEW.role <> OLD.role OR NEW.user_id <> OLD.user_id
        OR NEW.organization_id <> OLD.organization_id
    ) THEN
        RAISE EXCEPTION
            'Membership identity, organization and role are immutable; use separate identities'
            USING ERRCODE = '23514';
    END IF;
    PERFORM 1 FROM users WHERE id = NEW.user_id FOR UPDATE;
    IF EXISTS (
        SELECT 1 FROM organization_memberships
        WHERE user_id = NEW.user_id AND id <> NEW.id AND role <> NEW.role
    ) THEN
        RAISE EXCEPTION 'Admin and employee identities must be separate' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION actflow_check_single_admin() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME = 'organizations' THEN
        IF TG_OP <> 'DELETE' THEN PERFORM actflow_verify_organization_admin(NEW.id); END IF;
        IF TG_OP = 'DELETE' THEN PERFORM actflow_verify_organization_admin(OLD.id); END IF;
    ELSE
        IF TG_OP <> 'DELETE' THEN
            PERFORM actflow_verify_organization_admin(NEW.organization_id);
        END IF;
        IF TG_OP <> 'INSERT' THEN
            PERFORM actflow_verify_organization_admin(OLD.organization_id);
        END IF;
    END IF;
    RETURN NULL;
END $$;

CREATE FUNCTION actflow_check_workspace_assignment() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'DELETE' THEN PERFORM actflow_verify_employee_assignment(NEW.id); END IF;
    RETURN NULL;
END $$;

CREATE FUNCTION actflow_revalidate_member_assignments() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE assignment_id uuid;
BEGIN
    IF TG_OP <> 'DELETE' THEN
        FOR assignment_id IN SELECT id FROM workspace_memberships
            WHERE organization_id = NEW.organization_id AND user_id = NEW.user_id
        LOOP PERFORM actflow_verify_employee_assignment(assignment_id); END LOOP;
    END IF;
    IF TG_OP <> 'INSERT' THEN
        FOR assignment_id IN SELECT id FROM workspace_memberships
            WHERE organization_id = OLD.organization_id AND user_id = OLD.user_id
        LOOP PERFORM actflow_verify_employee_assignment(assignment_id); END LOOP;
    END IF;
    RETURN NULL;
END $$;

CREATE FUNCTION actflow_revalidate_user_authority() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE scope_id uuid;
BEGIN
    IF NEW.status IS NOT DISTINCT FROM OLD.status
       AND NEW.deleted_at IS NOT DISTINCT FROM OLD.deleted_at THEN
        RETURN NULL;
    END IF;
    FOR scope_id IN SELECT organization_id FROM organization_memberships WHERE user_id = NEW.id
    LOOP PERFORM actflow_verify_organization_admin(scope_id); END LOOP;
    FOR scope_id IN SELECT id FROM workspace_memberships WHERE user_id = NEW.id
    LOOP PERFORM actflow_verify_employee_assignment(scope_id); END LOOP;
    RETURN NULL;
END $$;

CREATE FUNCTION actflow_revalidate_container_assignments() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE assignment_id uuid;
BEGIN
    IF TG_TABLE_NAME = 'organizations' THEN
        FOR assignment_id IN SELECT id FROM workspace_memberships WHERE organization_id = NEW.id
        LOOP PERFORM actflow_verify_employee_assignment(assignment_id); END LOOP;
    ELSE
        FOR assignment_id IN SELECT id FROM workspace_memberships WHERE workspace_id = NEW.id
        LOOP PERFORM actflow_verify_employee_assignment(assignment_id); END LOOP;
    END IF;
    RETURN NULL;
END $$;
"""

_TRIGGERS = """
CREATE TRIGGER trg_membership_identity BEFORE INSERT OR UPDATE ON organization_memberships
FOR EACH ROW EXECUTE FUNCTION actflow_guard_member_identity();
CREATE CONSTRAINT TRIGGER trg_membership_single_admin
AFTER INSERT OR UPDATE OR DELETE ON organization_memberships
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION actflow_check_single_admin();
CREATE CONSTRAINT TRIGGER trg_organization_single_admin
AFTER INSERT OR UPDATE OR DELETE ON organizations
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION actflow_check_single_admin();
CREATE CONSTRAINT TRIGGER trg_workspace_employee_authority
AFTER INSERT OR UPDATE ON workspace_memberships
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION actflow_check_workspace_assignment();
CREATE CONSTRAINT TRIGGER trg_member_workspace_authority
AFTER INSERT OR UPDATE OR DELETE ON organization_memberships
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION actflow_revalidate_member_assignments();
CREATE CONSTRAINT TRIGGER trg_user_organization_authority AFTER UPDATE ON users
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION actflow_revalidate_user_authority();
CREATE CONSTRAINT TRIGGER trg_organization_workspace_authority AFTER UPDATE ON organizations
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
EXECUTE FUNCTION actflow_revalidate_container_assignments();
CREATE CONSTRAINT TRIGGER trg_workspace_container_authority AFTER UPDATE ON workspaces
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
EXECUTE FUNCTION actflow_revalidate_container_assignments();
"""


def upgrade() -> None:
    op.execute(_PREFLIGHT)
    op.add_column(
        "organization_memberships",
        sa.Column("can_create_workspaces", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0")
    )
    op.create_check_constraint("ck_user_token_version_nonnegative", "users", "token_version >= 0")
    op.create_check_constraint(
        "ck_organization_membership_role", "organization_memberships", "role IN ('admin', 'member')"
    )
    op.create_check_constraint(
        "ck_organization_membership_status",
        "organization_memberships",
        "status IN ('active', 'inactive', 'removed')",
    )
    op.create_check_constraint(
        "ck_organization_membership_removal",
        "organization_memberships",
        "(status = 'removed') = (deleted_at IS NOT NULL)",
    )
    op.create_index(
        "uq_organization_active_admin",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("role = 'admin' AND status = 'active' AND deleted_at IS NULL"),
    )
    op.drop_constraint("ck_memory_scope_ownership", "memory_records", type_="check")
    op.create_check_constraint(
        "ck_memory_scope_ownership",
        "memory_records",
        "(scope IN ('private', 'admin_private') AND owner_user_id IS NOT NULL "
        "AND workspace_id IS NULL) OR "
        "(scope = 'workspace' AND owner_user_id IS NULL AND workspace_id IS NOT NULL) OR "
        "(scope = 'organization' AND owner_user_id IS NULL AND workspace_id IS NULL)",
    )
    # asyncpg prepares one statement at a time; preserve each function's dollar-quoted body.
    for definition in _FUNCTIONS.strip().split("\n\nCREATE FUNCTION "):
        op.execute(
            definition
            if definition.startswith("CREATE FUNCTION ")
            else "CREATE FUNCTION " + definition
        )
    for definition in _TRIGGERS.strip().split(";"):
        if definition.strip():
            op.execute(definition)


def downgrade() -> None:
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM memory_records WHERE scope = 'admin_private') THEN "
        "RAISE EXCEPTION 'Admin-private memory requires an explicit rollback retention decision'; "
        "END IF; END $$;"
    )
    for name, table in (
        ("trg_workspace_container_authority", "workspaces"),
        ("trg_organization_workspace_authority", "organizations"),
        ("trg_user_organization_authority", "users"),
        ("trg_member_workspace_authority", "organization_memberships"),
        ("trg_workspace_employee_authority", "workspace_memberships"),
        ("trg_organization_single_admin", "organizations"),
        ("trg_membership_single_admin", "organization_memberships"),
        ("trg_membership_identity", "organization_memberships"),
    ):
        op.execute(f"DROP TRIGGER {name} ON {table}")
    for name in (
        "actflow_revalidate_container_assignments()",
        "actflow_revalidate_user_authority()",
        "actflow_revalidate_member_assignments()",
        "actflow_check_workspace_assignment()",
        "actflow_check_single_admin()",
        "actflow_guard_member_identity()",
        "actflow_verify_employee_assignment(uuid)",
        "actflow_verify_organization_admin(uuid)",
    ):
        op.execute(f"DROP FUNCTION {name}")
    op.drop_constraint("ck_memory_scope_ownership", "memory_records", type_="check")
    op.create_check_constraint(
        "ck_memory_scope_ownership",
        "memory_records",
        "(scope = 'private' AND owner_user_id IS NOT NULL AND workspace_id IS NULL) OR "
        "(scope = 'workspace' AND owner_user_id IS NULL AND workspace_id IS NOT NULL) OR "
        "(scope = 'organization' AND owner_user_id IS NULL AND workspace_id IS NULL)",
    )
    op.drop_index("uq_organization_active_admin", table_name="organization_memberships")
    op.drop_constraint(
        "ck_organization_membership_removal", "organization_memberships", type_="check"
    )
    op.drop_constraint(
        "ck_organization_membership_status", "organization_memberships", type_="check"
    )
    op.drop_constraint("ck_organization_membership_role", "organization_memberships", type_="check")
    op.drop_constraint("ck_user_token_version_nonnegative", "users", type_="check")
    op.drop_column("users", "token_version")
    op.drop_column("organization_memberships", "can_create_workspaces")
