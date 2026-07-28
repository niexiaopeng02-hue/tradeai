from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Customer, SalesTask
from app.services.sales_copilot.follow_up_agent import TaskCandidate
from app.core.time import to_utc_naive


class TaskAgent:
    """Persists task recommendations idempotently for the active TODO queue."""

    async def create_missing(
        self,
        db: AsyncSession,
        customer: Customer,
        candidates: list[TaskCandidate],
    ) -> tuple[list[SalesTask], int]:
        created: list[SalesTask] = []
        skipped = 0
        for candidate in candidates:
            exists = await db.scalar(select(SalesTask.id).where(
                SalesTask.customer_id == customer.id,
                SalesTask.task_type == candidate.task_type,
                SalesTask.status == "TODO",
            ))
            if exists:
                skipped += 1
                continue
            task = SalesTask(
                customer_id=customer.id,
                task_type=candidate.task_type,
                priority=candidate.priority,
                content=candidate.content,
                due_date=to_utc_naive(candidate.due_date),
            )
            db.add(task)
            created.append(task)
        if created:
            await db.flush()
        return created, skipped
