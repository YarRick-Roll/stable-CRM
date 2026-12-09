"""Интеграционные тесты API справочников лошадей и услуг.

Тесты используют ``httpx.AsyncClient`` с ``ASGITransport(app=app)`` и
подменяют зависимость ``get_db`` на сессию из фикстуры ``db_session``
(``tests/conftest.py``), аналогично ``tests/test_bookings_api.py``.
Каждый тест получает изолированное соединение (NullPool), поэтому данные не
просачиваются между тестами. Ради устойчивости к данным, закоммиченным в общую
БД предыдущими тестами броней, каждая сущность создаётся с уникальным именем и
проверяется по наличию/отсутствию именно этой записи.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.main import app
from tests.conftest import create_test_booking, create_test_horse, create_test_service

_PREFIX = "CATALOG TEST"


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


def _names(items: list[dict]) -> set[str]:
    return {item["name"] for item in items}


@pytest.mark.asyncio
async def test_horses_list_active_by_default(client, db_session):
    """GET /horses по умолчанию возвращает только активных лошадей."""
    active = await create_test_horse(
        db_session, name=f"{_PREFIX} Active Horse", is_active=True
    )
    await create_test_horse(
        db_session, name=f"{_PREFIX} Inactive Horse", is_active=False
    )

    resp = await client.get("/horses/")
    assert resp.status_code == 200, resp.text
    horses = resp.json()
    names = _names(horses)
    assert f"{_PREFIX} Active Horse" in names
    assert f"{_PREFIX} Inactive Horse" not in names
    found = next(h for h in horses if h["id"] == active.id)
    assert found["is_active"] is True


@pytest.mark.asyncio
async def test_horses_list_include_inactive(client, db_session):
    """GET /horses?include_inactive=True возвращает всех лошадей."""
    await create_test_horse(
        db_session, name=f"{_PREFIX} Active Horse", is_active=True
    )
    await create_test_horse(
        db_session, name=f"{_PREFIX} Inactive Horse", is_active=False
    )

    resp = await client.get("/horses/", params={"include_inactive": "true"})
    assert resp.status_code == 200, resp.text
    horses = resp.json()
    names = _names(horses)
    assert f"{_PREFIX} Active Horse" in names
    assert f"{_PREFIX} Inactive Horse" in names


@pytest.mark.asyncio
async def test_horses_with_date_counts_booked_and_remaining(client, db_session):
    """GET /horses?date=... считает booked_minutes/remaining_minutes, игнорируя canceled."""
    horse = await create_test_horse(
        db_session, name=f"{_PREFIX} Load Horse", max_daily_minutes=180
    )
    service = await create_test_service(db_session, name=f"{_PREFIX} Load Service")
    base = _base_time(1, hour=10)  # завтра 10:00 UTC
    day = base.date()

    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base,
        duration_minutes=60,
        status="confirmed",  # 10:00-11:00, учитывается
    )
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base + timedelta(hours=2),
        duration_minutes=60,
        status="canceled",  # 12:00-13:00, отменена — не учитывается
    )

    resp = await client.get("/horses/", params={"date": day.isoformat()})
    assert resp.status_code == 200, resp.text
    horses = resp.json()
    found = next(h for h in horses if h["id"] == horse.id)
    assert found["booked_minutes"] == 60
    assert found["remaining_minutes"] == max(180 - 60, 0)  # 120


@pytest.mark.asyncio
async def test_horses_with_date_remaining_clamped_at_zero(client, db_session):
    """remaining_minutes не уходит в negativo при превышении лимита."""
    horse = await create_test_horse(
        db_session, name=f"{_PREFIX} Overload Horse", max_daily_minutes=60
    )
    service = await create_test_service(db_session, name=f"{_PREFIX} Overload Service")
    base = _base_time(2, hour=10)
    day = base.date()

    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base,
        duration_minutes=60,
        status="confirmed",
    )
    await create_test_booking(
        db_session,
        horse=horse,
        service=service,
        start_time=base + timedelta(hours=1),
        duration_minutes=60,
        status="confirmed",  # сумма 120 > лимита 60
    )

    resp = await client.get("/horses/", params={"date": day.isoformat()})
    assert resp.status_code == 200, resp.text
    horses = resp.json()
    found = next(h for h in horses if h["id"] == horse.id)
    assert found["booked_minutes"] == 120
    assert found["remaining_minutes"] == 0


@pytest.mark.asyncio
async def test_horses_without_date_has_no_load_fields(client, db_session):
    """Без query date поля booked_minutes/remaining_minutes равны None."""
    horse = await create_test_horse(db_session, name=f"{_PREFIX} No Load Horse")

    resp = await client.get("/horses/")
    assert resp.status_code == 200, resp.text
    horses = resp.json()
    found = next(h for h in horses if h["id"] == horse.id)
    assert found["booked_minutes"] is None
    assert found["remaining_minutes"] is None


@pytest.mark.asyncio
async def test_services_list_active_by_default(client, db_session):
    """GET /services по умолчанию возвращает только активные услуги."""
    await create_test_service(
        db_session, name=f"{_PREFIX} Active Service", is_active=True
    )
    await create_test_service(
        db_session, name=f"{_PREFIX} Inactive Service", is_active=False
    )

    resp = await client.get("/services/")
    assert resp.status_code == 200, resp.text
    services = resp.json()
    names = _names(services)
    assert f"{_PREFIX} Active Service" in names
    assert f"{_PREFIX} Inactive Service" not in names


@pytest.mark.asyncio
async def test_services_list_include_inactive(client, db_session):
    """GET /services?include_inactive=True возвращает все услуги."""
    await create_test_service(
        db_session, name=f"{_PREFIX} Active Service", is_active=True
    )
    await create_test_service(
        db_session, name=f"{_PREFIX} Inactive Service", is_active=False
    )

    resp = await client.get("/services/", params={"include_inactive": "true"})
    assert resp.status_code == 200, resp.text
    services = resp.json()
    names = _names(services)
    assert f"{_PREFIX} Active Service" in names
    assert f"{_PREFIX} Inactive Service" in names
