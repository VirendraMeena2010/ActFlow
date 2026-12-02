from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.llm_usage import LLMUsage
from app.observability.langfuse import safe_metadata


async def persist_usage(session: AsyncSession, record: dict[str, Any]) -> None:
    details = safe_metadata(
        record.get("details") if isinstance(record.get("details"), dict) else None
    )
    details.update(
        safe_metadata(
            {
                key: record.get(key)
                for key in (
                    "request_id",
                    "correlation_id",
                    "workflow_id",
                    "job_id",
                    "tool_id",
                    "user_id",
                )
            }
        )
    )
    usage = LLMUsage(
        request_id=record["request_id"],
        organization_id=record.get("organization_id"),
        workspace_id=record.get("workspace_id"),
        provider=record["provider"],
        model=record["model"],
        task_type=record["task_type"],
        input_tokens=record.get("input_tokens", 0),
        output_tokens=record.get("output_tokens", 0),
        total_tokens=record.get("total_tokens", 0),
        estimated_cost=record.get("estimated_cost"),
        latency_ms=record.get("latency_ms", 0.0),
        status=record.get("status", "success"),
        retry_count=record.get("retry_count", 0),
        fallback_used=record.get("fallback_used", False),
        usage_reported_by_provider=record.get("usage_reported_by_provider", False),
        details=details or None,
    )
    session.add(usage)
    async with asyncio.timeout(2.0):
        await session.commit()
