"""Точка входа приложения CRM-Третьяково.

Инициализирует FastAPI-приложение, подключает роутеры API и healthcheck.
"""

from fastapi import FastAPI

from app.routers import bookings

app = FastAPI(
    title="CRM-Третьяково",
    description="Управление расписанием занятий и загруженностью лошадей",
    version="0.1.0",
)


@app.get("/health", tags=["health"], summary="Проверка живости сервиса")
async def healthcheck() -> dict[str, str]:
    """Простая проверка работоспособности API."""
    return {"status": "ok"}


app.include_router(bookings.router)
