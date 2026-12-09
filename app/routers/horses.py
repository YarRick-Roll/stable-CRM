"""Роутер справочника лошадей: список с расчётом суточной загрузки на дату.

При передаче ``date`` для каждой лошади считается ``booked_minutes`` — сумма
длительностей броней на эту дату со статусом, отличным от "canceled", и
``remaining_minutes`` — остаток до суточного лимита ``max_daily_minutes``
(неотрицательный).
"""

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.booking import Booking
from app.models.horse import Horse
from app.schemas.horse import HorseResponse

router = APIRouter(prefix="/horses", tags=["horses"])


@router.get(
    "/",
    response_model=list[HorseResponse],
    summary="Список лошадей",
)
async def list_horses(
    include_inactive: bool = False,
    date: date | None = None,
    db: AsyncSession = Depends(get_db),
) -> list[HorseResponse]:
    """Возвращает список лошадей.

    По умолчанию возвращаются только активные лошади
    (``include_inactive=False``). При передаче ``date`` для каждой лошади
    дополнительно вычисляются ``booked_minutes`` и ``remaining_minutes``
    на основе броней за указанную дату (отменённые — ``"canceled"`` — не
    учитываются).
    """
    query = select(Horse)
    if not include_inactive:
        query = query.where(Horse.is_active.is_(True))

    result = await db.execute(query)
    horses = result.scalars().all()

    booked_by_horse: dict[int, int] = {}
    if date is not None:
        bookings_query = (
            select(Booking.horse_id, func.sum(Booking.duration_minutes))
            .where(cast(Booking.start_time, Date) == date)
            .where(Booking.status != "canceled")
            .group_by(Booking.horse_id)
        )
        bookings_result = await db.execute(bookings_query)
        for horse_id, total in bookings_result.all():
            booked_by_horse[horse_id] = int(total or 0)

    response: list[HorseResponse] = []
    for horse in horses:
        booked = booked_by_horse.get(horse.id, 0)
        remaining = max(horse.max_daily_minutes - booked, 0)
        response.append(
            HorseResponse(
                id=horse.id,
                name=horse.name,
                birth_year=horse.birth_year,
                owner_name=horse.owner_name,
                max_daily_minutes=horse.max_daily_minutes,
                is_active=horse.is_active,
                booked_minutes=booked if date is not None else None,
                remaining_minutes=remaining if date is not None else None,
            )
        )
    return response
