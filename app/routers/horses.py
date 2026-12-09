"""Роутер справочника лошадей: список с расчётом суточной загрузки на дату.

При передаче ``date`` для каждой лошади считается ``booked_minutes`` — сумма
длительностей броней на эту дату со статусом, отличным от "canceled", и
``remaining_minutes`` — остаток до суточного лимита ``max_daily_minutes``
(неотрицательный).

CRUD-операции: создание, получение по ID и частичное обновление лошади.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.booking import Booking
from app.models.horse import Horse
from app.schemas.horse import HorseCreate, HorseResponse, HorseUpdate

router = APIRouter(prefix="/horses", tags=["horses"])


async def _get_horse_or_404(db: AsyncSession, horse_id: int) -> Horse:
    """Возвращает лошадь по ID или бросает HTTP 404, если не найдена."""
    result = await db.execute(select(Horse).where(Horse.id == horse_id))
    horse = result.scalar_one_or_none()
    if horse is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Лошадь с id={horse_id} не найдена.",
        )
    return horse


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


@router.post(
    "/",
    response_model=HorseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать лошадь",
)
async def create_horse(
    data: HorseCreate,
    db: AsyncSession = Depends(get_db),
) -> HorseResponse:
    """Создаёт новую лошадь с указанными атрибутами."""
    horse = Horse(
        name=data.name,
        birth_year=data.birth_year,
        owner_name=data.owner_name,
        max_daily_minutes=data.max_daily_minutes,
        is_active=data.is_active,
    )
    db.add(horse)
    await db.commit()
    await db.refresh(horse)
    return HorseResponse.model_validate(horse)


@router.get(
    "/{horse_id}",
    response_model=HorseResponse,
    summary="Лошадь по ID",
)
async def get_horse(
    horse_id: int = Path(..., description="ID лошади"),
    db: AsyncSession = Depends(get_db),
) -> HorseResponse:
    """Возвращает лошадь по ID или HTTP 404, если не найдена."""
    horse = await _get_horse_or_404(db, horse_id)
    return HorseResponse.model_validate(horse)


@router.patch(
    "/{horse_id}",
    response_model=HorseResponse,
    summary="Частично обновить лошадь",
)
async def update_horse(
    horse_id: int = Path(..., description="ID лошади"),
    data: HorseUpdate = ...,
    db: AsyncSession = Depends(get_db),
) -> HorseResponse:
    """Частно обновляет поля лошади по ID.

    Возвращает HTTP 404, если лошадь не найдена. Передаются только те поля,
    которые нужно изменить.
    """
    horse = await _get_horse_or_404(db, horse_id)
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(horse, field, value)
    await db.commit()
    await db.refresh(horse)
    return HorseResponse.model_validate(horse)
