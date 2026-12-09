"""Pydantic-схемы для сущности лошадей (Horses).

Описывают contratto ответа по лошади, включая опциональные поля суточной
нагрузки, которые заполняются при передаче даты в GET /horses.
"""

from pydantic import BaseModel, ConfigDict


class HorseCreate(BaseModel):
    """Данные для создания новой лошади."""

    name: str
    birth_year: int | None = None
    owner_name: str | None = None
    max_daily_minutes: int = 180
    is_active: bool = True


class HorseUpdate(BaseModel):
    """Поля для частичного обновления лошади (все опциональны)."""

    name: str | None = None
    birth_year: int | None = None
    owner_name: str | None = None
    max_daily_minutes: int | None = None
    is_active: bool | None = None


class HorseResponse(BaseModel):
    """Ответ по лошади со всеми полями модели ``Horse``.

    Поля ``booked_minutes`` и ``remaining_minutes`` заполняются только при
    передаче query-параметра ``date`` в эндпоинте ``GET /horses``:
    ``booked_minutes`` — сумма минут активных (не "canceled") броней на дату,
    ``remaining_minutes`` — остаток до суточного лимита ``max_daily_minutes``
    (неотрицательный).
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    birth_year: int | None = None
    owner_name: str | None = None
    max_daily_minutes: int
    is_active: bool
    booked_minutes: int | None = None
    remaining_minutes: int | None = None
