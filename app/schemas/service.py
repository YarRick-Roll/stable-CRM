"""Pydantic-схемы для сущности услуг (Services).

Описывают contratto ответа по услуге со всеми полями модели ``Service``.
"""

from pydantic import BaseModel, ConfigDict


class ServiceCreate(BaseModel):
    """Данные для создания новой услуги."""

    name: str
    description: str | None = None
    duration_minutes: int = 60
    price: float
    is_active: bool = True


class ServiceUpdate(BaseModel):
    """Поля для частичного обновления услуги (все опциональны)."""

    name: str | None = None
    description: str | None = None
    duration_minutes: int | None = None
    price: float | None = None
    is_active: bool | None = None


class ServiceCreate(BaseModel):
    """Данные для создания новой услуги."""

    name: str
    description: str | None = None
    duration_minutes: int = 60
    price: float
    is_active: bool = True


class ServiceUpdate(BaseModel):
    """Поля для частичного обновления услуги (все опциональны)."""

    name: str | None = None
    description: str | None = None
    duration_minutes: int | None = None
    price: float | None = None
    is_active: bool | None = None


class ServiceResponse(BaseModel):
    """Ответ по услуге со всеми полями модели ``Service``."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    duration_minutes: int
    price: float
    is_active: bool
