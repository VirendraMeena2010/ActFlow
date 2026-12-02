import asyncio
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import Organization, OrganizationMembership, User, Workspace


def test_create_user_and_organization(database_engine):
    async def run():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            user = User(email="founder@example.com", password_hash="x", display_name="Founder")
            org = Organization(name="Acme", slug="acme")
            session.add_all([user, org])
            await session.commit()
            await session.refresh(user)
            await session.refresh(org)
            assert user.id is not None
            assert org.id is not None

    asyncio.run(run())


def test_membership_and_workspace_relationship(database_engine):
    async def run():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            user = User(email="u@example.com", password_hash="x", display_name="User")
            org = Organization(name="Org", slug="org")
            session.add_all([user, org])
            await session.flush()
            membership = OrganizationMembership(
                organization_id=org.id, user_id=user.id, role="owner"
            )
            session.add(membership)
            workspace = Workspace(
                organization_id=org.id, workspace_type="general", name="General", created_by=user.id
            )
            session.add(workspace)
            await session.commit()
            result = await session.execute(
                select(Workspace).where(Workspace.organization_id == org.id)
            )
            assert result.scalars().first() is not None

    asyncio.run(run())


def test_unique_email_constraint(database_engine):
    async def run():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            session.add(User(email="dup@example.com", password_hash="x", display_name="A"))
            await session.commit()
        async with factory() as session:
            session.add(User(email="dup@example.com", password_hash="x", display_name="B"))
            with pytest.raises(Exception):
                await session.commit()

    asyncio.run(run())


def test_foreign_key_constraint(database_engine):
    async def run():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as session:
            ws = Workspace(organization_id=uuid.uuid4(), workspace_type="general")
            session.add(ws)
            with pytest.raises(Exception):
                await session.commit()

    asyncio.run(run())
