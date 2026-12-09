"""Роутер расписания на день ('расконёвка').

GET /schedule?date=YYYY-MM-DD возвращает всех активных лошадей с их бронями
на указанную дату, сгруппированными по лошади, и расчётом суточной
загрузки (booked_minutes / remaining_minutes) относительно
max_daily_minutes.

Отменённые брони (статус "canceled") и брони на другие даты не учитываются.
Неактивные лошади в ответ не попадают. Лошади без броней на день попадают
в ответ с пустым списком броней и booked_minutes = 0.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.booking import Booking
from app.models.horse import Horse
from app.models.service import Service
from app.schemas.schedule import (
    DailyScheduleResponse,
    ScheduleBookingItem,
    ScheduleHorseRow,
)

router = APIRouter(tags=["schedule"])

# Статус брони, который исключается из расписания (свободный слот).
_CANCELED_STATUS = "canceled"


@router.get(
    "/schedule",
    response_model=DailyScheduleResponse,
    summary="Расписание на день (расконёвка)",
)
async def daily_schedule(
    date: date = Query(..., description="Дата расписания в формате YYYY-MM-DD"),
    db: AsyncSession = Depends(get_db),
) -> DailyScheduleResponse:
    """Возвращает расписание занятий на выбранную дату.

    Для каждой активной лошади (даже без броней на этот день) выдаёт строку
    со списком её броней (кроме ``"canceled"`` и броней на другие даты),
    отсортированных по ``start_time``, и расчётом суточной загрузки:
    ``booked_minutes`` — сумма минут броней, ``remaining_minutes`` —
    неотрицательный остаток до ``max_daily_minutes``.

    Запросы к БД: один на список активных лошадей, один на брони дня с
    названием услуги через JOIN (без N+1).
    """
    # 1. Активные лошади, отсортированные по имени и id.
    horses_query = (
        select(Horse)
        .where(Horse.is_active.is_(True))
        .order_by(Horse.name, Horse.id)
    )
    horses_result = await db.execute(horses_query)
    horses = horses_result.scalars().all()

    # 2. Брони на дату (не "canceled") с названием услуги — один запрос с JOIN.
    bookings_query = (
        select(Booking, Service.name.label("service_name"))
        .join(Service, Booking.service_id == Service.id, isouter=True)
        .where(cast(Booking.start_time, Date) == date)
        .where(Booking.status != _CANCELED_STATUS)
        .order_by(Booking.start_time)
    )
    bookings_result = await db.execute(bookings_query)
    booking_rows = bookings_result.all()

    # 3. Группируем брони по лошади (порядок по start_time сохраняется из запроса).
    bookings_by_horse: dict[int, list[tuple[Booking, str]]] = {}
    for booking, service_name in booking_rows:
        bookings_by_horse.setdefault(booking.horse_id, []).append((booking, service_name))

    # 4. Собираем ответ: строка по каждой активной лошади.
    horse_rows: list[ScheduleHorseRow] = []
    for horse in horses:
        horse_bookings = bookings_by_horse.get(horse.id, [])
        booked_minutes = sum(booking.duration_minutes for booking, _ in horse_bookings)
        remaining_minutes = max(horse.max_daily_minutes - booked_minutes, 0)

        items = [
            ScheduleBookingItem(
                id=booking.id,
                service_id=booking.service_id,
                service_name=service_name or "",
                client_name=booking.client_name,
                start_time=booking.start_time,
                duration_minutes=booking.duration_minutes,
                status=booking.status,
                notes=booking.notes,
            )
            for booking, service_name in horse_bookings
        ]

        horse_rows.append(
            ScheduleHorseRow(
                horse_id=horse.id,
                horse_name=horse.name,
                max_daily_minutes=horse.max_daily_minutes,
                booked_minutes=booked_minutes,
                remaining_minutes=remaining_minutes,
                bookings=items,
            )
        )

    return DailyScheduleResponse(date=date, horses=horse_rows)
