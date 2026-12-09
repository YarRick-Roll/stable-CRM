"""Интеграционные тесты API бронирований.

Тесты используют ``httpx.AsyncClient`` с ``ASGITransport(app=app)`` и
подменяют зависимость ``get_db`` на сессию из фикстуры ``db_session``
(``tests/conftest.py``), поэтому приложение и тесты работают в одной
тестовой сессии без конфликтов соединений asyncpg.
Каждый тест получает изолированное соединение (NullPool), поэтому данные не
просачиваются между тестами.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.main import app
from tests.conftest import create_test_booking, create_test_horse, create_test_service


def _base_time(days_ahead: int, hour: int = 10) -> datetime:
    """Время в будущем с обнуленными минутами/секундами (UTC)."""
    return (
        datetime.now(timezone.utc) + timedelta(days=days_ahead)
    ).replace(hour=hour, minute=0, second=0, microsecond=0)


def _booking_payload(
    horse_id: int,
    service_id: int,
    start_time: datetime,
    *,
    duration_minutes: int | None = None,
    client_name: str = "Клиент API",
    notes: str | None = None,
) -> dict:
    payload = {
        "horse_id": horse_id,
        "service_id": service_id,
        "start_time": start_time.isoformat(),
        "client_name": client_name,
    }
    if duration_minutes is not None:
        payload["duration_minutes"] = duration_minutes
    if notes is not None:
        payload["notes"] = notes
    return payload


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


@pytest.mark.asyncio
async def test_create_booking_and_retrieve_by_date(client, db_session):
    """Создание брони (201) и её получение через GET /bookings?date=."""
    horse = await create_test_horse(db_session, name="API Horse 1", max_daily_minutes=180)
    service = await create_test_service(db_session, name="API Service 1", duration_minutes=60)
    start = _base_time(1, hour=10)

    resp = await client.post("/bookings/", json=_booking_payload(horse.id, service.id, start, notes="Первое занятие"))
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["id"] is not None
    assert data["status"] == "pending"
    assert data["client_name"] == "Клиент API"
    assert data["duration_minutes"] == 60  # взято из услуги (duration_minutes не передан)
    assert data["horse_id"] == horse.id
    assert data["service_id"] == service.id

    day = start.date().isoformat()
    resp = await client.get("/bookings/", params={"date": day})
    assert resp.status_code == 200, resp.text
    bookings = resp.json()
    assert any(b["id"] == data["id"] for b in bookings)
    found = next(b for b in bookings if b["id"] == data["id"])
    assert found["horse_id"] == horse.id
    assert found["status"] == "pending"


@pytest.mark.asyncio
async def test_create_booking_overlap_rejected(client, db_session):
    """Пересечение по времени с существующей бронью -> HTTP 400."""
    horse = await create_test_horse(db_session, name="API Horse 2", max_daily_minutes=240)
    service = await create_test_service(db_session, name="API Service 2", duration_minutes=60)
    base = _base_time(2, hour=10)

    await create_test_booking(
        db_session, horse=horse, service=service, start_time=base,
        duration_minutes=60, status="confirmed",  # 10:00-11:00
    )

    resp = await client.post(
        "/bookings/",
        json=_booking_payload(horse.id, service.id, base + timedelta(minutes=30), client_name="Конфликтный клиент"),  # 10:30-11:30
    )
    assert resp.status_code == 400, resp.text
    assert "Конфликт" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_create_booking_daily_limit_exceeded(client, db_session):
    """Превышение суточного лимита лошади (max_daily_minutes) -> HTTP 400."""
    horse = await create_test_horse(db_session, name="API Horse 3", max_daily_minutes=120)
    service = await create_test_service(db_session, name="API Service 3", duration_minutes=60)
    base = _base_time(3, hour=9)

    await create_test_booking(
        db_session, horse=horse, service=service, start_time=base,
        duration_minutes=60, status="confirmed",  # 09:00-10:00, использовано 60/120
    )

    # Ровно в лимит (60 + 60 = 120) — проходит.
    resp = await client.post(
        "/bookings/",
        json=_booking_payload(horse.id, service.id, base + timedelta(hours=2), duration_minutes=60),
    )
    assert resp.status_code == 201, resp.text

    # Превышение лимита (60 + 60 + 61 = 121 > 120) — ошибка.
    resp = await client.post(
        "/bookings/",
        json=_booking_payload(horse.id, service.id, base + timedelta(hours=4), duration_minutes=61),
    )
    assert resp.status_code == 400, resp.text
    assert "суточный лимит" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_move_booking_to_free_time_and_conflict(client, db_session):
    """PATCH /bookings/{id}: перенос на свободное время (200) и отказ при конфликте (400)."""
    horse = await create_test_horse(db_session, name="API Horse 4", max_daily_minutes=240)
    service = await create_test_service(db_session, name="API Service 4", duration_minutes=60)
    base = _base_time(4, hour=10)

    b1 = await create_test_booking(
        db_session, horse=horse, service=service, start_time=base,
        duration_minutes=60, status="confirmed",  # 10:00-11:00
    )
    b2 = await create_test_booking(
        db_session, horse=horse, service=service, start_time=base + timedelta(hours=2),
        duration_minutes=60, status="confirmed",  # 12:00-13:00
    )

    # Перенос b1 на свободное время 13:30-14:30 (не пересекается с b2).
    resp = await client.patch(
        f"/bookings/{b1.id}",
        json={"start_time": (base + timedelta(hours=3, minutes=30)).isoformat()},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == b1.id
    assert "13:30" in resp.json()["start_time"]

    # Попытка перенести b1 на занятое b2 время 12:00-13:00 -> конфликт, b1 исключается из проверки.
    resp = await client.patch(
        f"/bookings/{b1.id}",
        json={"start_time": (base + timedelta(hours=2)).isoformat()},
    )
    assert resp.status_code == 400, resp.text
    assert "Конфликт" in resp.json()["detail"]

    # Редактирование несуществующей брони -> 404.
    resp = await client.patch("/bookings/0", json={"client_name": "Неизвестный"})
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_cancel_booking_frees_slot(client, db_session):
    """PATCH /bookings/{id}/status -> canceled освобождает слот для новой брони."""
    horse = await create_test_horse(db_session, name="API Horse 5", max_daily_minutes=180)
    service = await create_test_service(db_session, name="API Service 5", duration_minutes=60)
    base = _base_time(5, hour=10)

    b = await create_test_booking(
        db_session, horse=horse, service=service, start_time=base,
        duration_minutes=60, status="confirmed",  # 10:00-11:00
    )

    # Отмена брони.
    resp = await client.patch(f"/bookings/{b.id}/status", json={"status": "canceled"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "canceled"

    # Смена статуса несуществующей брони -> 404.
    resp = await client.patch("/bookings/0/status", json={"status": "completed"})
    assert resp.status_code == 404, resp.text

    # Недопустимый переход: canceled -> completed -> 400.
    resp = await client.patch(f"/bookings/{b.id}/status", json={"status": "completed"})
    assert resp.status_code == 400, resp.text
    assert "Недопустимый переход" in resp.json()["detail"]

    # Неверное значение статуса -> 422 (ошибка валидации Pydantic).
    resp = await client.patch(f"/bookings/{b.id}/status", json={"status": "unknown_status"})
    assert resp.status_code == 422, resp.text

    # Слот освободился (отменённые не учитываются валидатором) -> новая бронь на то же время: 201.
    resp = await client.post("/bookings/", json=_booking_payload(horse.id, service.id, base))
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_booking_list_filters(client, db_session):
    """GET /bookings: фильтрация по лошади и статусу."""
    horse1 = await create_test_horse(db_session, name="API Horse 6a", max_daily_minutes=180)
    horse2 = await create_test_horse(db_session, name="API Horse 6b", max_daily_minutes=180)
    service = await create_test_service(db_session, name="API Service 6", duration_minutes=60)
    base = _base_time(6, hour=10)

    await create_test_booking(db_session, horse=horse1, service=service, start_time=base, status="confirmed")
    await create_test_booking(db_session, horse=horse2, service=service, start_time=base, status="canceled")

    day = base.date().isoformat()

    resp = await client.get("/bookings/", params={"date": day})
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    resp = await client.get("/bookings/", params={"date": day, "horse_id": horse1.id})
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["horse_id"] == horse1.id

    resp = await client.get("/bookings/", params={"date": day, "status": "canceled"})
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["status"] == "canceled"
