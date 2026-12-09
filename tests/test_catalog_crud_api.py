"""Интеграционные тесты CRUD-API справочников лошадей и услуг.

Проверяют создание (POST), получение по ID (GET) и частичное обновление (PATCH)
лошадей и услуг, а также возврат 404 при запросе несуществующего ID.
Используют ``httpx.AsyncClient`` с ``ASGITransport(app=app)`` и фикстуру
``db_session`` из ``tests/conftest.py``. Каждый тест получает изолированное
соединение (NullPool), поэтому данные не просачиваются между тестами.
"""

from httpx import ASGITransport, AsyncClient

import pytest

from app.database import get_db
from app.main import app
from tests.conftest import create_test_horse, create_test_service

_PREFIX = "CRUD CATALOG TEST"
_NOT_FOUND_ID = 999999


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
async def test_create_horse(client, db_session):
    """POST /horses создаёт лошадь и возвращает 201 с полями лошади."""
    payload = {
        "name": f"{_PREFIX} New Horse",
        "birth_year": 2020,
        "owner_name": "New Owner",
        "max_daily_minutes": 240,
        "is_active": True,
    }
    resp = await client.post("/horses/", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["name"] == payload["name"]
    assert data["birth_year"] == payload["birth_year"]
    assert data["owner_name"] == payload["owner_name"]
    assert data["max_daily_minutes"] == payload["max_daily_minutes"]
    assert data["is_active"] is True
    assert "id" in data and isinstance(data["id"], int)


@pytest.mark.asyncio
async def test_get_horse_by_id(client, db_session):
    """GET /horses/{id} возвращает существующую лошадь (200)."""
    horse = await create_test_horse(
        db_session, name=f"{_PREFIX} Get Horse", max_daily_minutes=200
    )

    resp = await client.get(f"/horses/{horse.id}")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["id"] == horse.id
    assert data["name"] == f"{_PREFIX} Get Horse"
    assert data["max_daily_minutes"] == 200


@pytest.mark.asyncio
async def test_update_horse(client, db_session):
    """PATCH /horses/{id} частично обновляет лимит и активность (200)."""
    horse = await create_test_horse(
        db_session, name=f"{_PREFIX} Update Horse", max_daily_minutes=180, is_active=True
    )

    resp = await client.patch(
        f"/horses/{horse.id}",
        json={"max_daily_minutes": 300, "is_active": False},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["id"] == horse.id
    assert data["max_daily_minutes"] == 300
    assert data["is_active"] is False
    # Поля, не переданные в PATCH, не изменились.
    assert data["name"] == f"{_PREFIX} Update Horse"


@pytest.mark.asyncio
async def test_get_horse_not_found(client, db_session):
    """GET /horses/{id} для несуществующего ID возвращает 404."""
    resp = await client.get(f"/horses/{_NOT_FOUND_ID}")
    assert resp.status_code == 404, resp.text
    assert "detail" in resp.json()


@pytest.mark.asyncio
async def test_create_service(client, db_session):
    """POST /services создаёт услугу и возвращает 201 с полями услуги."""
    payload = {
        "name": f"{_PREFIX} New Service",
        "description": "Описание новой услуги",
        "duration_minutes": 90,
        "price": 2500.0,
        "is_active": True,
    }
    resp = await client.post("/services/", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["name"] == payload["name"]
    assert data["description"] == payload["description"]
    assert data["duration_minutes"] == payload["duration_minutes"]
    assert data["price"] == payload["price"]
    assert data["is_active"] is True
    assert "id" in data and isinstance(data["id"], int)


@pytest.mark.asyncio
async def test_get_service_by_id(client, db_session):
    """GET /services/{id} возвращает существующую услугу (200)."""
    service = await create_test_service(
        db_session, name=f"{_PREFIX} Get Service", duration_minutes=60, price=1500.0
    )

    resp = await client.get(f"/services/{service.id}")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["id"] == service.id
    assert data["name"] == f"{_PREFIX} Get Service"
    assert data["duration_minutes"] == 60


@pytest.mark.asyncio
async def test_update_service(client, db_session):
    """PATCH /services/{id} частично обновляет длительность, цену, активность (200)."""
    service = await create_test_service(
        db_session,
        name=f"{_PREFIX} Update Service",
        duration_minutes=60,
        price=1500.0,
        is_active=True,
    )

    resp = await client.patch(
        f"/services/{service.id}",
        json={"duration_minutes": 120, "price": 3000.0, "is_active": False},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["id"] == service.id
    assert data["duration_minutes"] == 120
    assert data["price"] == 3000.0
    assert data["is_active"] is False
    assert data["name"] == f"{_PREFIX} Update Service"


@pytest.mark.asyncio
async def test_get_service_not_found(client, db_session):
    """GET /services/{id} для несуществующего ID возвращает 404."""
    resp = await client.get(f"/services/{_NOT_FOUND_ID}")
    assert resp.status_code == 404, resp.text
    assert "detail" in resp.json()
