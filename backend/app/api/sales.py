from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from app.api.auth import get_current_user
from app.api.customers import owned_customer, profile_options
from app.database import get_db
from app.models import Customer, CustomerActivity, SalesTask, User
from app.schemas.domain import (
    CopilotRunResult, EmailDraft, FollowUpEmailRequest, OpportunityResult,
    SalesTaskOut, SalesTaskStatusUpdate,
)
from app.services.sales_copilot import EmailWriterAgent, FollowUpAgent, OpportunityAgent, TaskAgent
from app.services.audit_service import record_audit
from app.core.time import utc_now_naive

router = APIRouter(tags=["sales-copilot"])


@router.get("/sales/tasks", response_model=list[SalesTaskOut])
async def list_sales_tasks(
    status: Literal["TODO", "DONE", "IGNORED"] | None = None,
    priority: Literal["HIGH", "MEDIUM", "LOW"] | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    statement = (
        select(SalesTask)
        .join(SalesTask.customer)
        .where(Customer.owner_user_id == user.id)
        .options(joinedload(SalesTask.customer))
    )
    if status:
        statement = statement.where(SalesTask.status == status)
    if priority:
        statement = statement.where(SalesTask.priority == priority)
    order = {"HIGH": 1, "MEDIUM": 2, "LOW": 3}
    tasks = list((await db.scalars(statement.order_by(SalesTask.due_date, SalesTask.created_at))).unique().all())
    return sorted(tasks, key=lambda task: (order[task.priority], task.due_date))


@router.patch("/sales/tasks/{task_id}", response_model=SalesTaskOut)
async def update_sales_task(
    task_id: int,
    payload: SalesTaskStatusUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await db.scalar(
        select(SalesTask)
        .join(SalesTask.customer)
        .where(SalesTask.id == task_id, Customer.owner_user_id == user.id)
        .options(joinedload(SalesTask.customer))
    )
    if not task:
        raise HTTPException(404, "Sales task not found")
    previous = task.status
    task.status = payload.status
    if payload.status == "DONE":
        if task.customer.status == "NEW" and task.task_type == "REPLY_INQUIRY":
            task.customer.status = "CONTACTED"
        task.customer.last_contact_time = utc_now_naive()
        db.add(CustomerActivity(
            customer_id=task.customer_id,
            activity_type="FOLLOW_UP",
            content=f"完成销售任务：{task.content}",
            related_id=task.id,
        ))
    record_audit(
        db, user, "SALES_TASK_STATUS_CHANGED", "sales_task", task.id,
        before={"status": previous}, after={"status": payload.status}, request=request,
    )
    await db.commit()
    await db.refresh(task)
    return task


@router.post("/customers/{customer_id}/opportunity", response_model=OpportunityResult)
async def analyze_opportunity(
    customer_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    result = await OpportunityAgent().analyze(customer, customer.inquiries)
    record_audit(
        db, user, "AI_OPPORTUNITY_ANALYSIS_TRIGGERED", "customer", customer.id,
        after=result.model_dump(), request=request,
    )
    await db.commit()
    return result


@router.post("/customers/{customer_id}/follow-up-email", response_model=EmailDraft)
async def generate_follow_up_email(
    customer_id: int,
    payload: FollowUpEmailRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    return await EmailWriterAgent().write(customer, customer.inquiries, payload.purpose)


@router.post("/sales/copilot/run", response_model=CopilotRunResult)
async def run_sales_copilot(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customers = list((await db.scalars(
        select(Customer)
        .where(Customer.owner_user_id == user.id, Customer.status.notin_(["WON", "LOST"]))
        .options(profile_options())
    )).unique().all())
    opportunity_agent = OpportunityAgent()
    follow_up_agent = FollowUpAgent()
    task_agent = TaskAgent()
    created = skipped = high_value = 0
    for customer in customers:
        result = await opportunity_agent.analyze(customer, customer.inquiries)
        if result.level == "HIGH":
            high_value += 1
        candidates = follow_up_agent.recommend(customer, customer.inquiries)
        new_tasks, duplicate_count = await task_agent.create_missing(db, customer, candidates)
        created += len(new_tasks)
        skipped += duplicate_count
    record_audit(
        db, user, "AI_SALES_COPILOT_RUN", "sales_copilot", None,
        after={"customers_analyzed": len(customers), "tasks_created": created}, request=request,
    )
    await db.commit()
    return CopilotRunResult(
        customers_analyzed=len(customers),
        tasks_created=created,
        tasks_skipped=skipped,
        high_value_customers=high_value,
    )
