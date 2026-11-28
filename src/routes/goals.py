"""Per-user loans and savings; intentionally separate from the budget."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..db import goals as store
from ..db.facade import DataContext
from ..dependencies import get_data, require_write
from ..goal_validation import goal_fields, money
from ..helpers import get_user_id, templates

router = APIRouter(prefix="/budget/goals")


@router.get("")
async def overview(request: Request, ctx: DataContext = Depends(get_data)):
    return templates.TemplateResponse(
        request,
        "goals.html",
        {
            "goals": ctx.goals(),
            "outlays": ctx.outlays(),
            "demo_mode": ctx.demo,
            "demo_advanced": ctx.advanced,
            "today": date.today().isoformat(),
        },
    )


@router.post("/add", dependencies=[Depends(require_write("/budget/goals"))])
async def add(request: Request):
    form = await request.form()
    try:
        fields = goal_fields(form)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    goal_id = store.add_goal(get_user_id(request), **fields)
    return RedirectResponse(f"/budget/goals/{goal_id}", status_code=303)


@router.post(
    "/{goal_id}/entries/add", dependencies=[Depends(require_write("/budget/goals"))]
)
async def add_entry(request: Request, goal_id: int):
    form = await request.form()
    try:
        amount = money(form.get("amount"))
        store.add_entry(
            get_user_id(request),
            goal_id,
            kind=form.get("kind"),
            amount=amount,
            occurred_on=form.get("occurred_on"),
            note=form.get("note", ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/goals/{goal_id}", status_code=303)


@router.post(
    "/{goal_id}/entries/{entry_id}/edit",
    dependencies=[Depends(require_write("/budget/goals"))],
)
async def edit_entry(request: Request, goal_id: int, entry_id: int):
    form = await request.form()
    try:
        store.edit_entry(
            get_user_id(request),
            goal_id,
            entry_id,
            kind=form.get("kind"),
            amount=money(form.get("amount")),
            occurred_on=form.get("occurred_on"),
            note=form.get("note", ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/goals/{goal_id}", status_code=303)


@router.post(
    "/{goal_id}/entries/{entry_id}/delete",
    dependencies=[Depends(require_write("/budget/goals"))],
)
async def delete_entry(request: Request, goal_id: int, entry_id: int):
    try:
        store.delete_entry(get_user_id(request), goal_id, entry_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/goals/{goal_id}", status_code=303)


@router.post("/{goal_id}/edit", dependencies=[Depends(require_write("/budget/goals"))])
async def edit_goal(request: Request, goal_id: int):
    form = await request.form()
    try:
        store.edit_goal(get_user_id(request), goal_id, form)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/goals/{goal_id}", status_code=303)


@router.post(
    "/{goal_id}/delete", dependencies=[Depends(require_write("/budget/goals"))]
)
async def delete_goal(request: Request, goal_id: int):
    try:
        store.delete_goal(get_user_id(request), goal_id)
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse("/budget/goals", status_code=303)


@router.get("/{goal_id}")
async def detail(request: Request, goal_id: int, ctx: DataContext = Depends(get_data)):
    try:
        goal = ctx.goal(goal_id)
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return templates.TemplateResponse(
        request,
        "goal_detail.html",
        {
            "goal": goal,
            "demo_mode": ctx.demo,
            "demo_advanced": ctx.advanced,
            "today": date.today().isoformat(),
            "labels": {
                "repay": "Afdrag",
                "borrow": "Ekstra lån",
                "deposit": "Indbetaling",
                "withdraw": "Udbetaling",
            },
        },
    )
