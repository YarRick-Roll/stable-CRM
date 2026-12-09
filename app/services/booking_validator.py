"""Модуль для валидации создания новой брони лошади."""

from datetime import datetime, timedelta, date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.horse import Horse
from app.models.booking import Booking
from app.models.service import Service


async def validate_booking(
    db: AsyncSession,
    horse_id: int,
    service_id: int,
    start_time: datetime,
    duration_minutes: int | None = None,
    exclude_booking_id: int | None = None,
) -> dict[str, Any]:
    """
    Валидирует возможность создания новой брони лошади.

    Проверяет:
    1. Существование Horse и Service с is_active=True.
    2. Если duration_minutes не передан, берётся из service.duration_minutes.
    3. Вычисляет end_time = start_time + timedelta(minutes=duration_minutes).
    4. Проверяет пересечение времени с уже существующими бронями (статус != 'canceled').
    5. Проверяет суточный лимит работы лошади (max_daily_minutes) для даты start_time.date().

    Параметры:
        db: AsyncSession — сессия SQLAlchemy.
        horse_id: int — ID лошади.
        service_id: int — ID услуги.
        start_time: datetime — время начала бронирования.
        duration_minutes: int | None — длительность в минутах (если None, берётся из службы).
        exclude_booking_id: int | None — ID брони для исключения из проверок (например, редактирование существующей).

    Возвращает словарь с полями:
        - duration_minutes: int — подтверждённая длительность бронирования в минутах.
        - end_time: datetime — время окончания бронирования.
        - used_minutes_after: int — суммарные минут использования лошади за день после добавления новой брони.

    Исключения (на русском):
        - ValueError: если Horse или Service не существуют или неактивны.
        - ValueError: если длительность <= 0.
        - ValueError: при обнаружении конфликта по времени с существующей бронью.
        - ValueError: при превышении суточного лимита работы лошади.
    """

    # === 1. Проверка существования и активности Horse ===
    horse_result = await db.execute(select(Horse).where(Horse.id == horse_id))
    horse = horse_result.scalar_one_or_none()

    if not horse:
        raise ValueError(f"Лошадь с id={horse_id} не найдена.")

    if not horse.is_active:
        raise ValueError(f"Лошадь '{horse.name}' неактивна (is_active=False).")

    # === 2. Проверка существования и активности Service ===
    service_result = await db.execute(select(Service).where(Service.id == service_id))
    service = service_result.scalar_one_or_none()

    if not service:
        raise ValueError(f"Услуга с id={service_id} не найдена.")

    if not service.is_active:
        raise ValueError(f"Услуга '{service.name}' неактивна (is_active=False).")

    # === 3. Определение duration_minutes ===
    if duration_minutes is None:
        duration_minutes = service.duration_minutes

    if duration_minutes <= 0:
        raise ValueError(
            f"Длительность бронирования должна быть больше 0 минут. "
            f"Указано: {duration_minutes} мин."
        )

    # === 4. Вычисление end_time ===
    end_time = start_time + timedelta(minutes=duration_minutes)

    # === 5. Запрос существующих броней лошади (статус != 'canceled') ===
    # Исключаем exclude_booking_id, если передан (например, для редактирования брони)
    bookings_query = (
        select(Booking)
        .where(Booking.horse_id == horse_id)
        .where(Booking.status != "canceled")
    )

    if exclude_booking_id is not None:
        # Для исключения используем не strict comparison (exclude можно использовать для редактирования)
        bookings_query = bookings_query.where(Booking.id != exclude_booking_id)

    existing_bookings_result = await db.execute(bookings_query)
    existing_bookings = existing_bookings_result.scalars().all()

    # === 6. Проверка пересечения интервалов времени ===
    for booking in existing_bookings:
        b_start_time = booking.start_time
        b_end_time = b_start_time + timedelta(minutes=booking.duration_minutes)

        # Пересечение интервалов [b.start, b.end) и [start_time, end_time)
        # Есть пересечение, если start < b_end AND end > b_start
        if start_time < b_end_time and end_time > b_start_time:
            conflict_start = max(start_time, b_start_time)
            conflict_end = min(end_time, b_end_time)
            raise ValueError(
                f"Конфликт времени с существующей бронью: {booking.client_name}. "
                f"Пересечение с [{b_start_time.strftime('%Y-%m-%d %H:%M')}, "
                f"{b_end_time.strftime('%Y-%m-%d %H:%M')}]. "
                f"Предлагаемое время: [{start_time.strftime('%Y-%m-%d %H:%M')}, "
                f"{end_time.strftime('%Y-%m-%d %H:%M')}]."
            )

    # === 7. Проверка суточного лимита работы лошади ===
    day_date = start_time.date()

    # Суммируем duration_minutes по всем активным броням за этот день (не canceled)
    total_used_minutes = sum(
        booking.duration_minutes
        for booking in existing_bookings
        if booking.start_time.date() == day_date
    )

    # Добавляем новую бронь
    total_used_minutes += duration_minutes

    max_daily_limit = horse.max_daily_minutes

    if total_used_minutes > max_daily_limit:
        exceeded_by = total_used_minutes - max_daily_limit
        raise ValueError(
            f"Превышен суточный лимит работы лошади '{horse.name}'. "
            f"Текущее использование: {total_used_minutes} мин, "
            f"новый заказ: {duration_minutes} мин, "
            f"суммарно: {total_used_minutes} мин. "
            f"Лимит: {max_daily_limit} мин (максимум)."
        )

    # === 8. Возвращаем результат валидации ===
    return {
        "duration_minutes": duration_minutes,
        "end_time": end_time,
        "used_minutes_after": total_used_minutes,
    }
