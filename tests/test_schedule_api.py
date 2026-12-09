"""Интеграционные тесты API расписания на день ('расконёвка').

Тесты используют ``httpx.AsyncClient`` с ``ASGITransport(app=app)`` и
подменяют зависимость ``get_db`` на сессию из фикстуры ``db_session``
(``tests/conftest.py``), аналогично ``tests/test_bookings_api.py``.
Каждый тест получает изолированное соединение (NullPool), поэтому данные не
просачиваются между тестами. Каждая сущность создаётся с уникальным именем
(префикс ``SCHED TEST``) для устойчивости к данным из других тестов.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.main import app
from tests.conftest import create_test_booking, create_test_horse, create_test_service

_PREFIX = "SCHED TEST"


@pytest.fixture
async def client(db_session):
    """HTTP-клиент приложения, использующий тестовую сессию БД ``db_session``."""

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(get_db, None)


def _base_time(days_ahead: int, hour: int = 10) -> datetime:
    """Время в будущем с обнуленными минутами/секундами (UTC)."""
    return (
        datetime.now(timezone.utc) + timedelta(days=days_ahead)
    ).replace(hour=hour, minute=0, second=0, microsecond=0)


def _rows(data: dict) -> dict[int, dict]:
    """Возвращает строки расписания, проиндексированные по horse_id."""
    return {row["horse_id"]: row for row in data["horses"]}


@pytest.mark.asyncio
async def test_schedule_returns_active_horses_only(client, db_session):
    """GET /schedule возвращает только активных лошадей, даже без броней на день."""
    active = await create_test_horse(
        db_session, name=f"{_PREFIX} Active Horse", max_daily_minutes=180
    )
    await create_test_horse(
        db_session,
        name=f"{_PREFIX} Inactive Horse",
        is_active=False,
        max_daily_minutes=180,
    )
    day = _base_time(30).date()

    resp = await client.get("/schedule", params={"date": day.isoformat()})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["date"] == day.isoformat()

    names = {row["horse_name"] for row in data["horses"]}
    assert f"{_PREFIX} Active Horse" in names
    assert f"{_PREFIX} Inactive Horse" not in names

    row = _rows(data)[active.id]
    assert row["horse_name"] == f"{_PREFIX} Active Horse"
    assert row["max_daily_minutes"] == 180
    assert row["booked_minutes"] == 0
    assert row["remaining_minutes"] == 180
    assert row["bookings"] == []


@pytest.mark.asyncio
async def test_schedule_groups_bookings_with_load(client, db_session):
    """Группировка броней по лошадям, подстановка service_name, booked/remaining.

    Игнорируются отменённые брони ("canceled") и брони на другие даты;
    брони внутри лошади сортируются по start_time.
    """
    horse1 = await create_test_horse(
        db_session, name=f"{_PREFIX} Horse 1", max_daily_minutes=180
    )
    horse2 = await create_test_horse(
        db_session, name=f"{_PREFIX} Horse 2", max_daily_minutes=120
    )
    service = await create_test_service(db_session, name=f"{_PREFIX} Service")
    base = _base_time(31, hour=10)  # день D 10:00 UTC
    day = base.date()
    other_day = (base + timedelta(days=1)).date()

    # horse1: две брони на day (10:00 и 14:00), одна canceled на day,
    # одна confirmed на other_day — canceled и другие даты не должны попасть.
    b_early = await create_test_booking(
        db_session,
        horse=horse1,
        service=service,
        start_time=base,
        duration_minutes=60,
        status="confirmed",
        client_name="Клиент рано",
    )
    b_late = await create_test_booking(
        db_session,
        horse=horse1,
        service=service,
        start_time=base + timedelta(hours=4),
        duration_minutes=60,
        status="confirmed",
        client_name="Клиент поздно",
    )
    await create_test_booking(
        db_session,
        horse=horse1,
        service=service,
        start_time=base + timedelta(hours=2),
        duration_minutes=60,
        status="canceled",
        client_name="Отменённый клиент",
    )
    await create_test_booking(
        db_session,
        horse=horse1,
        service=service,
        start_time=base + timedelta(days=1, hours=2),
        duration_minutes=60,
        status="confirmed",
        client_name="Клиент другого дня",
    )
    # horse2: без броней на day.

    resp = await client.get("/schedule", params={"date": day.isoformat()})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["date"] == day.isoformat()

    rows = _rows(data)
    assert horse1.id in rows
    assert horse2.id in rows

    row1 = rows[horse1.id]
    assert row1["horse_name"] == f"{_PREFIX} Horse 1"
    assert row1["max_daily_minutes"] == 180
    assert row1["booked_minutes"] == 120  # 60 + 60, canceled не считается
    assert row1["remaining_minutes"] == 60  # 180 - 120
    assert len(row1["bookings"]) == 2
    # Сортировка по start_time: сначала 10:00 ("рано"), потом 14:00 ("поздно").
    assert [b["client_name"] for b in row1["bookings"]] == ["Клиент рано", "Клиент поздно"]
    assert row1["bookings"][0]["id"] == b_early.id
    assert row1["bookings"][1]["id"] == b_late.id
    for b in row1["bookings"]:
        assert b["service_id"] == service.id
        assert b["service_name"] == f"{_PREFIX} Service"
        assert b["status"] != "canceled"
        assert b["notes"] is None

    row2 = rows[horse2.id]
    assert row2["horse_name"] == f"{_PREFIX} Horse 2"
    assert row2["max_daily_minutes"] == 120
    assert row2["booked_minutes"] == 0
    assert row2["remaining_minutes"] == 120
    assert row2["bookings"] == []


@pytest.mark.asyncio
async def test_schedule_remaining_clamped_at_zero(client, db_session):
    """remaining_minutes не уходит в negativo при превышении суточного лимита."""
    horse = await create_test_horse(
        db_session, name=f"{_PREFIX} Overload Horse", max_daily_minutes=60
    )
    service = await create_test_service(db_session, name=f"{_PREFIX} Overload Service")
    base = _base_time(32, hour=9)
    day = base.date()

    await create_test_booking(
        db_session, horse=horse, service=service, start_time=base,
        duration_minutes=60, status="confirmed",
    )
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base + timedelta(hours=1),
        duration_minutes=60,
        status="confirmed",  # сумма 120 > лимита 60
    )

    resp = await client.get("/schedule", params={"date": day.isoformat()})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    row = _rows(data)[horse.id]
    assert row["booked_minutes"] == 120
    assert row["remaining_minutes"] == 0  # max(60 - 120, 0)
