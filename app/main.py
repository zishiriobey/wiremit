from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, urlencode

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload


@app.exception_handler(RequestValidationError)
async def invalid_request_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    messages = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": "Invalid request: " + "; ".join(messages)},
    )


@app.get("/health")
def health(db: DbSession) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable",
        ) from exc
    return {"status": "ok"}


@app.post(
    "/transfers",
    response_model=TransferResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_transfer(payload: TransferCreate, db: DbSession) -> Transfer:
    customer = db.get(Customer, payload.customerId)
    if customer is None:
        raise HTTPException(status_code=400, detail="Customer does not exist")

    recipient = db.get(Recipient, payload.recipientId)
    if recipient is None:
        raise HTTPException(status_code=400, detail="Recipient does not exist")
    if recipient.customer_id != customer.id:
        raise HTTPException(
            status_code=400,
            detail="Recipient does not belong to this customer",
        )

    fee = calculate_fee(payload.amount)
    transfer = Transfer(
        customer_id=customer.id,
        recipient_id=recipient.id,
        amount=payload.amount,
        fee=fee,
        total=payload.amount + fee,
        status=TransferStatus.PENDING.value,
        created_at=datetime.now(timezone.utc),
    )
    db.add(transfer)
    db.commit()
    db.refresh(transfer)
    return transfer
@app.get("/health")
def health(db: DbSession) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable",
        ) from exc
    return {"status": "ok"}


@app.post(
    "/transfers",
    response_model=TransferResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_transfer(payload: TransferCreate, db: DbSession) -> Transfer:
    customer = db.get(Customer, payload.customerId)
    if customer is None:
        raise HTTPException(status_code=400, detail="Customer does not exist")

    recipient = db.get(Recipient, payload.recipientId)
    if recipient is None:
        raise HTTPException(status_code=400, detail="Recipient does not exist")
    if recipient.customer_id != customer.id:
        raise HTTPException(
            status_code=400,
            detail="Recipient does not belong to this customer",
        )

    fee = calculate_fee(payload.amount)
    transfer = Transfer(
        customer_id=customer.id,
        recipient_id=recipient.id,
        amount=payload.amount,
        fee=fee,
        total=payload.amount + fee,
        status=TransferStatus.PENDING.value,
        created_at=datetime.now(timezone.utc),
    )
    db.add(transfer)
    db.commit()
    db.refresh(transfer)
    return transfer