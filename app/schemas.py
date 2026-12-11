from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

class TransferStatus(str, Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    DONE = "DONE"

class TransferCreate(BaseModel):
    customerId: int = Field(gt=0)
    recipientId: int = Field(gt=0)
    amount: Decimal = Field(ge=Decimal("10.00"), le=Decimal("1000.00"))

    @field_validator("amount")
    @classmethod
    def amount_has_at_most_two_decimal_places(cls, value: Decimal) -> Decimal:
        if value.as_tuple().exponent < -2:
            raise ValueError("amount must have no more than 2 decimal places")
        return value


class TransferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    customer_id: int = Field(alias="customerId")
    recipient_id: int = Field(alias="recipientId")
    amount: Decimal
    fee: Decimal
    total: Decimal
    status: TransferStatus
    created_at: datetime = Field(alias="createdAt")
