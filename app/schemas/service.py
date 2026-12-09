"""Pydantic-схемы для сущности услуг (Services).

Описывают contratto ответа по услуге со всеми полями модели ``Service``.
"""

from pydantic import BaseModel, ConfigDict


class ServiceResponse(BaseModel):
    """Ответ по услуге со всеми полями модели ``Service``."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    duration_minutes: int
    price: float
    is_active: bool
