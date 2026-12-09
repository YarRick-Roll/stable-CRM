"""Pydantic-схемы для эндпоинта расписания на день ('расконёвка').

Описывают contratto ответа GET /schedule: список активных лошадей с их
бронями на выбранную дату и расчёт суточной загрузки каждой лошади.
"""

from datetime import date, datetime

from pydantic import BaseModel


class ScheduleBookingItem(BaseModel):
    """Одна бронь в строке расписания лошади."""

    id: int
    service_id: int
    service_name: str
    client_name: str
    start_time: datetime
    duration_minutes: int
    status: str
    notes: str | None = None


class ScheduleHorseRow(BaseModel):
    """Строка расписания для одной лошади с её бронями на день."""

    horse_id: int
    horse_name: str
    max_daily_minutes: int
    booked_minutes: int
    remaining_minutes: int
    bookings: list[ScheduleBookingItem]


class DailyScheduleResponse(BaseModel):
    """Ответ GET /schedule: дата и строки расписания по активным лошадям."""

    date: date
    horses: list[ScheduleHorseRow]
