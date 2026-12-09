"""Роутер справочника услуг: список услуг."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.service import Service
from app.schemas.service import ServiceResponse

router = APIRouter(prefix="/services", tags=["services"])


@router.get(
    "/",
    response_model=list[ServiceResponse],
    summary="Список услуг",
)
async def list_services(
    include_inactive: bool = False,
    db: AsyncSession = Depends(get_db),
) -> list[ServiceResponse]:
    """Возвращает список услуг.

    По умолчанию возвращаются только активные услуги
    (``include_inactive=False``).
    """
    query = select(Service)
    if not include_inactive:
        query = query.where(Service.is_active.is_(True))

    result = await db.execute(query)
    services = result.scalars().all()
    return [ServiceResponse.model_validate(s) for s in services]
