import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import Organization
from app.db.models.llm_usage import LLMUsage
from app.llm import LLMGateway, MockProvider
from app.llm.persistence import persist_usage
from app.llm.types import LLMMessage, LLMRequest


def test_persisted_record_independently(database_engine):
    async def run():
        rid = f"req-{uuid.uuid4()}"
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        org_id = None
        async with factory() as s:
            org = Organization(name="Org", slug=f"org-{uuid.uuid4().hex[:6]}")
            s.add(org)
            await s.commit()
            org_id = org.id
        async with factory() as s:
            gw = LLMGateway(
                {"mock": MockProvider()},
                persist=lambda r: persist_usage(s, {**r, "organization_id": org_id}),
            )
            req = LLMRequest(
                messages=[LLMMessage("user", "hi")], request_id=rid, organization_id=str(org_id)
            )
            await gw.complete(req)
        # independent session
        async with factory() as s2:
            res = await s2.execute(select(LLMUsage).where(LLMUsage.request_id == rid))
            rows = res.scalars().all()
            assert len(rows) == 1
            r = rows[0]
            assert r.provider == "mock"
            assert r.total_tokens == 10
            assert r.status == "success"
            assert str(r.organization_id) == str(org_id)

    asyncio.run(run())
