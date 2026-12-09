"""Точка входа приложения CRM-Третьяково.

Инициализирует FastAPI-приложение, подключает роутеры API и healthcheck.
"""

from fastapi import FastAPI

from app.routers import bookings, horses, schedule, services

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
app.include_router(horses.router)
app.include_router(schedule.router)
app.include_router(services.router)
