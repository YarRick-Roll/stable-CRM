"""Pydantic-схемы для сущности бронирований (Bookings).

Описывают contratto API для создания, редактирования, смены статуса и
ответа по бронированию занятия с лошадью.
"""

import enum
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BookingStatus(str, enum.Enum):
    """Допустимые статусы бронирования.

    Соответствуют valeurs статуса поля ``Booking.status`` в модели и
    проектной документации (docs/db_schema.md).
    """

    pending = "pending"
    confirmed = "confirmed"
    canceled = "canceled"
    completed = "completed"


class BookingCreate(BaseModel):
    """Данные для создания новой бронирования."""

    horse_id: int
    service_id: int
    start_time: datetime
    duration_minutes: int | None = None
    client_name: str
    user_id: int | None = None
    notes: str | None = None


class BookingUpdate(BaseModel):
    """Поля для переноса/редактирования существующей брони (все опциональны)."""

    horse_id: int | None = None
    service_id: int | None = None
    start_time: datetime | None = None
    duration_minutes: int | None = None
    client_name: str | None = None
    notes: str | None = None


class BookingStatusUpdate(BaseModel):
    """Данные для смены статуса бронирования."""

    status: BookingStatus


class BookingResponse(BaseModel):
    """Ответ по бронированию со всеми полями модели ``Booking``."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    horse_id: int
    service_id: int
    user_id: int | None = None
    client_name: str
    start_time: datetime
    duration_minutes: int
    status: str
    notes: str | None = None
