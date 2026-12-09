"""Роутер бронирований: создание, список (расписание дня), редактирование, смена статуса.

Все эндпоинты прогоняют заявки через сервис ``validate_booking``, поэтому при
создании/переносе брони гарантируются:
1. отсутствие пересечения по времени у лошади (статус != 'canceled' не учитываются);
2. непревышение суточного лимита рабочих часов лошади (max_daily_minutes).

Исключения ``ValueError`` из валидатора мапятся на HTTP 400 с русскоязычным
``detail``, отсутствующие сущности — на HTTP 404.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import Date, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.booking import Booking
from app.schemas.booking import (
    BookingCreate,
    BookingResponse,
    BookingStatus,
    BookingStatusUpdate,
    BookingUpdate,
)
from app.services.booking_validator import validate_booking

router = APIRouter(prefix="/bookings", tags=["bookings"])

# Допустимые переходы статусов бронирования.
# Конечные статусы ('completed', 'canceled') не имеют исходящих переходов.
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"confirmed", "canceled"},
    "confirmed": {"completed", "canceled"},
    "completed": set(),
    "canceled": set(),
}


def _validation_error_to_http(exc: ValueError) -> HTTPException:
    """Преобразует ValueError валидатора в HTTPException 400 с русским detail."""
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


async def _get_booking_or_404(db: AsyncSession, booking_id: int) -> Booking:
    """Возвращает бронь по ID или бросает HTTP 404, если не найдена."""
    result = await db.execute(select(Booking).where(Booking.id == booking_id))
    booking = result.scalar_one_or_none()
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Бронь с id={booking_id} не найдена.",
        )
    return booking


@router.post(
    "/",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать бронь",
)
async def create_booking(
    data: BookingCreate,
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """Создаёт новую бронь после прохождения валидации (пересечения, лимит часов)."""
    try:
        validation = await validate_booking(
            db=db,
            horse_id=data.horse_id,
            service_id=data.service_id,
            start_time=data.start_time,
            duration_minutes=data.duration_minutes,
        )
    except ValueError as exc:
        raise _validation_error_to_http(exc) from exc

    booking = Booking(
        horse_id=data.horse_id,
        service_id=data.service_id,
        user_id=data.user_id,
        client_name=data.client_name,
        start_time=data.start_time,
        duration_minutes=validation["duration_minutes"],
        status=BookingStatus.pending.value,
        notes=data.notes,
    )
    db.add(booking)
    await db.commit()
    await db.refresh(booking)
    return BookingResponse.model_validate(booking)


@router.get(
    "/",
    response_model=list[BookingResponse],
    summary="Список броней (расписание на день)",
)
async def list_bookings(
    date: date | None = None,
    horse_id: int | None = None,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> list[BookingResponse]:
    """Возвращает список броней с опциональной фильтрацией по дате, лошади и статусу.

    Удобно для отображения горизонтального расписания на выбранный день.
    """
    query = select(Booking)

    if date is not None:
        query = query.where(cast(Booking.start_time, Date) == date)
    if horse_id is not None:
        query = query.where(Booking.horse_id == horse_id)
    if status is not None:
        query = query.where(Booking.status == status)

    result = await db.execute(query)
    bookings = result.scalars().all()
    return [BookingResponse.model_validate(b) for b in bookings]


@router.patch(
    "/{booking_id}",
    response_model=BookingResponse,
    summary="Перенести/редактировать бронь",
)
async def update_booking(
    booking_id: int = Path(..., description="ID бронирования"),
    data: BookingUpdate = ...,
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """Переносит/редактирует бронь с повторной проверкой валидатора.

    Текущая бронь исключается из проверки пересечений (``exclude_booking_id``).
    """
    booking = await _get_booking_or_404(db, booking_id)

    update_data = data.model_dump(exclude_unset=True)
    new_horse_id = update_data.get("horse_id", booking.horse_id)
    new_service_id = update_data.get("service_id", booking.service_id)
    new_start_time = update_data.get("start_time", booking.start_time)
    new_duration_minutes = update_data.get("duration_minutes", booking.duration_minutes)

    try:
        validation = await validate_booking(
            db=db,
            horse_id=new_horse_id,
            service_id=new_service_id,
            start_time=new_start_time,
            duration_minutes=new_duration_minutes,
            exclude_booking_id=booking.id,
        )
    except ValueError as exc:
        raise _validation_error_to_http(exc) from exc

    if "horse_id" in update_data:
        booking.horse_id = new_horse_id
    if "service_id" in update_data:
        booking.service_id = new_service_id
    if "start_time" in update_data:
        booking.start_time = new_start_time
    if "duration_minutes" in update_data:
        booking.duration_minutes = validation["duration_minutes"]
    if "client_name" in update_data:
        booking.client_name = update_data["client_name"]  # type: ignore[assignment]
    if "notes" in update_data:
        booking.notes = update_data["notes"]

    await db.commit()
    await db.refresh(booking)
    return BookingResponse.model_validate(booking)


@router.patch(
    "/{booking_id}/status",
    response_model=BookingResponse,
    summary="Сменить статус брони",
)
async def update_booking_status(
    booking_id: int = Path(..., description="ID бронирования"),
    data: BookingStatusUpdate = ...,
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """Меняет статус брони с проверкой допустимого перехода статусов.

    При отмене ('canceled') слот освобождается, так как валидатор не учитывает
    отменённые брони при проверке пересечений и суточного лимита.
    """
    booking = await _get_booking_or_404(db, booking_id)

    current_status = booking.status
    new_status = data.status.value

    if current_status == new_status:
        return BookingResponse.model_validate(booking)

    allowed = _ALLOWED_TRANSITIONS.get(current_status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Недопустимый переход статуса брони id={booking_id}: "
                f"'{current_status}' → '{new_status}'. "
                f"Разрешённые переходы из '{current_status}': {sorted(allowed)}."
            ),
        )

    booking.status = new_status
    await db.commit()
    await db.refresh(booking)
    return BookingResponse.model_validate(booking)
