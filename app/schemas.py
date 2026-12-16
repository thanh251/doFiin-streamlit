from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_serializer,
    model_validator,
)

NonEmptyName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterInput(InputModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=10, max_length=128)
    display_name: NonEmptyName


class LoginInput(InputModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)
    client_type: Literal["web", "mobile"]


class GoogleCredentialInput(InputModel):
    credential: str = Field(min_length=100, max_length=8192)


class RefreshInput(InputModel):
    refresh_token: str | None = Field(default=None, min_length=50, max_length=200)


class TokenOutput(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str | None = None


class UserOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    display_name: str
    has_password: bool
    created_at: datetime


class InstrumentOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    symbol: str
    name: str
    exchange: str
    asset_type: str
    currency: str
    is_active: bool


class AllocationInput(InputModel):
    instrument_id: UUID
    weight: Decimal = Field(gt=0, le=1, max_digits=12, decimal_places=10, allow_inf_nan=False)

    @field_validator("weight", mode="before", json_schema_input_type=str)
    @classmethod
    def decimal_string_only(cls, value):
        if not isinstance(value, (str, Decimal)):
            raise ValueError("weight must be a decimal string, e.g. '0.6' for 60%")
        return value


class ConfigurationInput(InputModel):
    allocations: list[AllocationInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_allocations(self):
        ids = [item.instrument_id for item in self.allocations]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate instrument_id")
        if sum((item.weight for item in self.allocations), Decimal("0")) > Decimal("1"):
            raise ValueError("Allocation weights must sum to at most 1 (100%)")
        return self


class PortfolioTransaction(InputModel):
    date: date
    instrument_id: UUID
    side: Literal["BUY", "SELL"]
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    price: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    fee: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    executed_at: datetime | None = None

    @model_validator(mode="after")
    def valid_execution(self):
        from datetime import UTC
        from zoneinfo import ZoneInfo

        if self.executed_at is not None:
            if self.executed_at.tzinfo is None:
                raise ValueError("Thời điểm khớp lệnh cần có múi giờ.")
            if self.executed_at > datetime.now(UTC):
                raise ValueError("Không ghi nhận giao dịch trong tương lai.")
            if self.executed_at.astimezone(ZoneInfo("America/New_York")).date() != self.date:
                raise ValueError("Ngày giao dịch phải khớp ngày New York của thời điểm khớp lệnh.")
        return self

    @model_serializer(mode="wrap")
    def serialize_trade(self, handler):
        result = handler(self)
        if self.executed_at is None:
            result.pop("executed_at", None)
        return result


class TransactionConfiguration(InputModel):
    expected_version: int = Field(ge=1)
    transactions: list[PortfolioTransaction] = Field(max_length=10000)


class PortfolioCreate(ConfigurationInput):
    allocations: list[AllocationInput] = Field(min_length=0, max_length=100)
    start_in_cash: bool = False
    name: NonEmptyName
    description: str | None = Field(default=None, max_length=2000)
    base_currency: Literal["USD"] = "USD"
    purchase_date: date | None = None
    initial_capital: Decimal = Field(
        default=Decimal("10000.00"), gt=0, le=1_000_000_000, max_digits=14, decimal_places=2
    )

    @model_validator(mode="after")
    def validate_purchase_date(self):
        if not self.allocations and not self.start_in_cash:
            raise ValueError("Chọn tài sản hoặc chọn khởi tạo hoàn toàn bằng tiền mặt.")
        if self.start_in_cash and not self.purchase_date:
            raise ValueError("Danh mục tiền mặt cần ngày khởi tạo.")
        if self.start_in_cash and self.allocations:
            raise ValueError("Danh mục khởi tạo tiền mặt không có phân bổ tài sản đầu kỳ.")
        if self.purchase_date and not date(2018, 1, 1) <= self.purchase_date <= date.today():
            raise ValueError("Purchase date must be between 2018 and today.")
        return self


class ConfigurationUpdate(ConfigurationInput):
    expected_version: int = Field(ge=1)
    purchase_date: date | None = None
    initial_capital: Decimal | None = Field(
        default=None, gt=0, le=1_000_000_000, max_digits=14, decimal_places=2
    )

    @model_validator(mode="after")
    def validate_purchase_date(self):
        if self.purchase_date and not date(2018, 1, 1) <= self.purchase_date <= date.today():
            raise ValueError("Purchase date must be between 2018 and today.")
        return self


class MetadataUpdate(InputModel):
    name: NonEmptyName
    description: str | None = Field(default=None, max_length=2000)
    expected_version: int = Field(ge=1)


class AllocationOutput(BaseModel):
    instrument_id: UUID
    symbol: str
    weight: Decimal

    @field_serializer("weight")
    def serialize_weight(self, value):
        return format(value, "f")


class VersionOutput(BaseModel):
    id: UUID
    version_number: int
    created_at: datetime
    purchase_date: date | None
    initial_capital: Decimal
    allocations: list[AllocationOutput]
    transactions: list[PortfolioTransaction] = Field(default_factory=list)


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    version_number: int
    created_at: datetime
    purchase_date: date | None
    initial_capital: Decimal


class PortfolioSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    description: str | None
    profile_role: Literal["default", "benchmark"] | None
    base_currency: str
    current_version: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class PortfolioDetail(PortfolioSummary):
    latest_version: VersionOutput
