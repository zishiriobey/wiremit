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

from app.database import get_db
from app.db_models import Customer, Recipient, Transfer
from app.fees import calculate_fee
from app.schemas import TransferCreate, TransferResponse, TransferStatus


APP_DIR = Path(__file__).parent
app = FastAPI(title="Wiremit Transfers API", version="1.0.0")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
templates = Jinja2Templates(directory=APP_DIR / "templates")
DbSession = Annotated[Session, Depends(get_db)]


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


@app.get("/transfers/{transfer_id}", response_model=TransferResponse)
def get_transfer(transfer_id: int, db: DbSession) -> Transfer:
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return transfer


@app.patch(
    "/transfers/{transfer_id}/cancel",
    response_model=TransferResponse,
)
def cancel_transfer(transfer_id: int, db: DbSession) -> Transfer:
    return transition_transfer(
        transfer_id,
        db,
        expected_status=TransferStatus.PENDING,
        new_status=TransferStatus.CANCELLED,
        action="cancelled",
    )


@app.patch(
    "/transfers/{transfer_id}/approve",
    response_model=TransferResponse,
)
def approve_transfer(transfer_id: int, db: DbSession) -> Transfer:
    return transition_transfer(
        transfer_id,
        db,
        expected_status=TransferStatus.PENDING,
        new_status=TransferStatus.PAID,
        action="approved",
    )


@app.patch(
    "/transfers/{transfer_id}/complete",
    response_model=TransferResponse,
)
def complete_transfer(transfer_id: int, db: DbSession) -> Transfer:
    return transition_transfer(
        transfer_id,
        db,
        expected_status=TransferStatus.PAID,
        new_status=TransferStatus.DONE,
        action="marked done",
    )


def transition_transfer(
    transfer_id: int,
    db: Session,
    expected_status: TransferStatus,
    new_status: TransferStatus,
    action: str,
) -> Transfer:
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if transfer.status != expected_status.value:
        raise HTTPException(
            status_code=409,
            detail=f"Only {expected_status.value} transfers can be {action}",
        )
    transfer.status = new_status.value
    db.commit()
    db.refresh(transfer)
    return transfer


@app.delete("/transfers/{transfer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transfer(transfer_id: int, db: DbSession) -> Response:
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    db.delete(transfer)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get(
    "/customers/{customer_id}/transfers",
    response_model=list[TransferResponse],
)
def list_customer_transfers(
    customer_id: int,
    db: DbSession,
    transfer_status: Annotated[
        TransferStatus | None, Query(alias="status")
    ] = None,
) -> list[Transfer]:
    if db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    statement = (
        select(Transfer)
        .options(joinedload(Transfer.recipient))
        .where(Transfer.customer_id == customer_id)
        .order_by(Transfer.created_at.desc(), Transfer.id.desc())
    )
    if transfer_status is not None:
        statement = statement.where(Transfer.status == transfer_status.value)
    return list(db.scalars(statement).all())


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def transfers_dashboard(
    request: Request,
    db: DbSession,
    customer_id: int | None = Query(default=None, alias="customer"),
    transfer_status: Annotated[
        TransferStatus | None, Query(alias="status")
    ] = None,
    message: str | None = None,
    kind: str = "success",
) -> HTMLResponse:
    customers = list(db.scalars(select(Customer).order_by(Customer.name)).all())
    recipients = list(db.scalars(select(Recipient).order_by(Recipient.name)).all())
    statement = (
        select(Transfer)
        .options(joinedload(Transfer.customer), joinedload(Transfer.recipient))
        .order_by(Transfer.created_at.desc(), Transfer.id.desc())
    )
    if customer_id is not None:
        statement = statement.where(Transfer.customer_id == customer_id)
    if transfer_status is not None:
        statement = statement.where(Transfer.status == transfer_status.value)

    transfers = list(db.scalars(statement).all())
    metrics = {
        "total": db.scalar(select(func.count()).select_from(Transfer)) or 0,
        "pending": db.scalar(
            select(func.count()).select_from(Transfer).where(
                Transfer.status == TransferStatus.PENDING.value
            )
        )
        or 0,
        "paid": db.scalar(
            select(func.count()).select_from(Transfer).where(
                Transfer.status == TransferStatus.PAID.value
            )
        )
        or 0,
        "done": db.scalar(
            select(func.count()).select_from(Transfer).where(
                Transfer.status == TransferStatus.DONE.value
            )
        )
        or 0,
    }
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "customers": customers,
            "recipients": recipients,
            "transfers": transfers,
            "metrics": metrics,
            "statuses": list(TransferStatus),
            "selected_customer": customer_id,
            "selected_status": transfer_status.value if transfer_status else "",
            "message": message,
            "message_kind": kind,
        },
    )


@app.post("/ui/transfers", include_in_schema=False)
async def create_transfer_from_dashboard(
    request: Request, db: DbSession
) -> Response:
    form = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    values = {key: items[-1] for key, items in form.items()}
    try:
        payload = TransferCreate.model_validate(
            {
                "customerId": values.get("customerId"),
                "recipientId": values.get("recipientId"),
                "amount": values.get("amount"),
            }
        )
        created = create_transfer(payload, db)
    except ValidationError as exc:
        message = "; ".join(error["msg"] for error in exc.errors())
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': message})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except HTTPException as exc:
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': str(exc.detail)})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        url=f"/?{urlencode({'message': f'Transfer #{created.id} created'})}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/ui/transfers/{transfer_id}/cancel", include_in_schema=False)
def cancel_transfer_from_dashboard(
    transfer_id: int, db: DbSession
) -> Response:
    try:
        cancel_transfer(transfer_id, db)
        return RedirectResponse(
            url=f"/?message=Transfer+%23{transfer_id}+cancelled",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except HTTPException as exc:
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': str(exc.detail)})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )


@app.post("/ui/transfers/{transfer_id}/approve", include_in_schema=False)
def approve_transfer_from_dashboard(
    transfer_id: int, db: DbSession
) -> Response:
    try:
        approve_transfer(transfer_id, db)
        return RedirectResponse(
            url=f"/?{urlencode({'message': f'Transfer #{transfer_id} approved'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except HTTPException as exc:
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': str(exc.detail)})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )


@app.post("/ui/transfers/{transfer_id}/complete", include_in_schema=False)
def complete_transfer_from_dashboard(
    transfer_id: int, db: DbSession
) -> Response:
    try:
        complete_transfer(transfer_id, db)
        return RedirectResponse(
            url=f"/?{urlencode({'message': f'Transfer #{transfer_id} marked done'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except HTTPException as exc:
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': str(exc.detail)})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )


@app.post("/ui/transfers/{transfer_id}/delete", include_in_schema=False)
def delete_transfer_from_dashboard(
    transfer_id: int, db: DbSession
) -> Response:
    try:
        delete_transfer(transfer_id, db)
        return RedirectResponse(
            url=f"/?{urlencode({'message': f'Transfer #{transfer_id} deleted'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except HTTPException as exc:
        return RedirectResponse(
            url=f"/?{urlencode({'kind': 'error', 'message': str(exc.detail)})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
