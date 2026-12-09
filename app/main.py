"""Точка входа приложения CRM-Третьяково.

Инициализирует FastAPI-приложение, подключает роутеры API и healthcheck.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.routers import bookings, horses, schedule, services

app = FastAPI(
    title="CRM-Третьяково",
    description="Управление расписанием занятий и загруженностью лошадей",
    version="0.1.0",
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Преобразует ошибки валидации Pydantic в ответ 422 с русскоязычным detail."""
    errors = []
    for err in exc.errors():
        loc = " → ".join(str(part) for part in err.get("loc", []))
        errors.append(f"{loc}: {err.get('msg')}")
    detail = "Ошибка валидации входных данных: " + "; ".join(errors)
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/health", tags=["health"], summary="Проверка живости сервиса")
async def healthcheck() -> dict[str, str]:
    """Простая проверка работоспособности API."""
    return {"status": "ok"}


app.include_router(bookings.router)
app.include_router(horses.router)
app.include_router(schedule.router)
app.include_router(services.router)
