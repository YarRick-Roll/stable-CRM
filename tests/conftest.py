"""Конфигурация pytest для CRM-Третьяково.

Определяет асинхронную фикстуру сессии БД и фабрики тестовых данных.
Для изоляции тестов используется отдельный движок с NullPool —
каждый тест получает своё соединение, которое не возвращается в общий пул.
Это предотвращает ошибки 'another operation is in progress' и
'cannot use Connection.transaction() in a manually started transaction'
при повторном использовании соединений asyncpg между тестами.
"""

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import settings
from app.models.booking import Booking
from app.models.horse import Horse
from app.models.service import Service

# === Тестовый движок с NullPool (без повторного использования соединений) ===
test_engine = create_async_engine(
    settings.database_url,
    poolclass=NullPool,
)

# === Тестовая фабрика сессий ===
TestAsyncSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Создаёт изолированную сессию БД для теста.

    Каждый тест получает своё собственное соединение (NullPool).
    Все изменения внутри теста выполняются в одной неявной транзакции
    ( factories используют flush, а не commit ). При выходе из async with
    сессия закрывается — не확irmed изменения откатываются, соединение
    уничтожается (не возвращается в пул).
    """
    async with TestAsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def create_test_horse(
    db: AsyncSession,
    *,
    name: str = "TestHorse",
    birth_year: int | None = 2018,
    owner_name: str | None = "Test Owner",
    max_daily_minutes: int = 180,
    is_active: bool = True,
) -> Horse:
    """Создаёт тестовую лошадь (без фиксации транзакции)."""
    horse = Horse(
        name=name,
        birth_year=birth_year,
        owner_name=owner_name,
        max_daily_minutes=max_daily_minutes,
        is_active=is_active,
    )
    db.add(horse)
    await db.flush()
    return horse


async def create_test_service(
    db: AsyncSession,
    *,
    name: str = "Test Service",
    description: str | None = "Test description",
    duration_minutes: int = 60,
    price: float = 1500.0,
    is_active: bool = True,
) -> Service:
    """Создаёт тестовую услугу (без фиксации транзакции)."""
    service = Service(
        name=name,
        description=description,
        duration_minutes=duration_minutes,
        price=price,
        is_active=is_active,
    )
    db.add(service)
    await db.flush()
    return service


async def create_test_booking(
    db: AsyncSession,
    *,
    horse: Horse | None = None,
    service: Service | None = None,
    user_id: int | None = None,
    client_name: str = "Test Client",
    start_time: datetime | None = None,
    duration_minutes: int | None = None,
    status: str = "confirmed",
    notes: str | None = None,
) -> Booking:
    """Создаёт тестовую бронь (без фиксации транзакции)."""
    if horse is None:
        horse = await create_test_horse(db)
    if service is None:
        service = await create_test_service(db)

    if start_time is None:
        start_time = datetime.now(timezone.utc) + timedelta(hours=1)

    resolved_duration = (
        duration_minutes
        if duration_minutes is not None
        else service.duration_minutes
    )

    booking = Booking(
        horse_id=horse.id,
        service_id=service.id,
        user_id=user_id,
        client_name=client_name,
        start_time=start_time,
        duration_minutes=resolved_duration,
        status=status,
        notes=notes,
    )
    db.add(booking)
    await db.flush()
    return booking
