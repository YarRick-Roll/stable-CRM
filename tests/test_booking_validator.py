"""Тесты для сервиса валидации броней validate_booking."""

from datetime import datetime, timedelta, timezone

import pytest

from app.services.booking_validator import validate_booking
from tests.conftest import (
    create_test_booking,
    create_test_horse,
    create_test_service,
)


@pytest.mark.asyncio
async def test_validate_booking_uses_service_duration(db_session):
    """Успешная бронь берёт длительность по умолчанию из услуги."""
    horse = await create_test_horse(db_session, name="TestHorse1", max_daily_minutes=180)
    service = await create_test_service(db_session, name="Test Service 1", duration_minutes=60)
    start_time = datetime.now(timezone.utc) + timedelta(hours=2)

    result = await validate_booking(
        db=db_session,
        horse_id=horse.id,
        service_id=service.id,
        start_time=start_time,
    )

    assert result is not None


@pytest.mark.asyncio
async def test_validate_booking_overlap_rejected_and_adjacent_allowed(db_session):
    """Пересечение слотов отклоняется, а запись стык в стык проходит."""
    horse = await create_test_horse(db_session, name="TestHorse2", max_daily_minutes=240)
    service = await create_test_service(db_session, name="Test Service 2", duration_minutes=60)
    base_time = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )

    # Бронь 10:00 - 11:00
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base_time,
        duration_minutes=60,
        status="confirmed",
    )

    # Пересечение 10:30 - 11:30 -> ошибка ValueError
    with pytest.raises(ValueError):
        await validate_booking(
            db=db_session,
            horse_id=horse.id,
            service_id=service.id,
            start_time=base_time + timedelta(minutes=30),
            duration_minutes=60,
        )

    # Стык в стык 11:00 - 12:00 -> должно пройти
    result = await validate_booking(
        db=db_session,
        horse_id=horse.id,
        service_id=service.id,
        start_time=base_time + timedelta(hours=1),
        duration_minutes=60,
    )
    assert result is not None


@pytest.mark.asyncio
async def test_validate_booking_ignores_canceled_and_checks_daily_limit(db_session):
    """Отменённые брони не учитываются, а превышение max_daily_minutes отклоняется."""
    horse = await create_test_horse(db_session, name="TestHorse3", max_daily_minutes=120)
    service = await create_test_service(db_session, name="Test Service 3", duration_minutes=60)
    base_time = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )

    # Отменённая бронь на 60 мин не должна тратить лимит
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base_time,
        duration_minutes=60,
        status="canceled",
    )

    # Подтверждённая бронь на 60 мин -> использовано 60 из 120
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base_time + timedelta(hours=2),
        duration_minutes=60,
        status="confirmed",
    )

    # Ещё 60 мин (ровно 120) -> проходит
    ok_result = await validate_booking(
        db=db_session,
        horse_id=horse.id,
        service_id=service.id,
        start_time=base_time + timedelta(hours=4),
        duration_minutes=60,
    )
    assert ok_result is not None

    # 61 мин (итого 121 > 120) -> ошибка ValueError
    with pytest.raises(ValueError):
        await validate_booking(
            db=db_session,
            horse_id=horse.id,
            service_id=service.id,
            start_time=base_time + timedelta(hours=6),
            duration_minutes=61,
        )


@pytest.mark.asyncio
async def test_validate_booking_exclude_booking_id(db_session):
    """При редактировании существующей брони она не конфликтует сама с собой."""
    horse = await create_test_horse(db_session, name="TestHorse4", max_daily_minutes=120)
    service = await create_test_service(db_session, name="Test Service 4", duration_minutes=60)
    start_time = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )

    existing = await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=start_time,
        duration_minutes=60,
        status="confirmed",
    )

    result = await validate_booking(
        db=db_session,
        horse_id=horse.id,
        service_id=service.id,
        start_time=start_time,
        duration_minutes=60,
        exclude_booking_id=existing.id,
    )
    assert result is not None