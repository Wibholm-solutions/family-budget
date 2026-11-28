"""Shared-account outlays; no bank transfers or budget postings."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..db import outlays as store
from ..db.facade import DataContext
from ..dependencies import get_data, require_write
from ..helpers import get_user_id, templates

router = APIRouter(prefix="/budget/outlays")


@router.post("/add", dependencies=[Depends(require_write("/budget/goals"))])
async def add(request: Request):
    try:
        ledger_id = store.add_ledger(get_user_id(request), await request.form())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return RedirectResponse(f"/budget/outlays/{ledger_id}", status_code=303)


@router.post(
    "/{ledger_id}/entries/add", dependencies=[Depends(require_write("/budget/goals"))]
)
async def add_entry(request: Request, ledger_id: int):
    try:
        store.add_entry(get_user_id(request), ledger_id, await request.form())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/outlays/{ledger_id}", status_code=303)


@router.post(
    "/{ledger_id}/entries/{entry_id}/edit",
    dependencies=[Depends(require_write("/budget/goals"))],
)
async def edit_entry(request: Request, ledger_id: int, entry_id: int):
    try:
        store.edit_entry(
            get_user_id(request), ledger_id, entry_id, await request.form()
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/outlays/{ledger_id}", status_code=303)


@router.post(
    "/{ledger_id}/edit", dependencies=[Depends(require_write("/budget/goals"))]
)
async def edit(request: Request, ledger_id: int):
    try:
        store.edit_ledger(get_user_id(request), ledger_id, await request.form())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/outlays/{ledger_id}", status_code=303)


@router.post(
    "/{ledger_id}/entries/{entry_id}/delete",
    dependencies=[Depends(require_write("/budget/goals"))],
)
async def delete_entry(request: Request, ledger_id: int, entry_id: int):
    try:
        store.delete_entry(get_user_id(request), ledger_id, entry_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse(f"/budget/outlays/{ledger_id}", status_code=303)


@router.post(
    "/{ledger_id}/delete", dependencies=[Depends(require_write("/budget/goals"))]
)
async def delete(request: Request, ledger_id: int):
    try:
        store.delete_ledger(get_user_id(request), ledger_id)
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return RedirectResponse("/budget/goals", status_code=303)


@router.get("/{ledger_id}")
async def detail(
    request: Request, ledger_id: int, ctx: DataContext = Depends(get_data)
):
    try:
        ledger = ctx.outlay(ledger_id)
    except LookupError:
        raise HTTPException(404, "Ikke fundet") from None
    return templates.TemplateResponse(
        request,
        "outlay_detail.html",
        {
            "ledger": ledger,
            "demo_mode": ctx.demo,
            "demo_advanced": ctx.advanced,
            "today": date.today().isoformat(),
        },
    )
