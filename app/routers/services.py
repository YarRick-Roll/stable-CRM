"""Роутер справочника услуг: список услуг и CRUD-операции."""

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.service import Service
from app.schemas.service import ServiceCreate, ServiceResponse, ServiceUpdate

router = APIRouter(prefix="/services", tags=["services"])


async def _get_service_or_404(db: AsyncSession, service_id: int) -> Service:
    """Возвращает услугу по ID или бросает HTTP 404, если не найдена."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Услуга с id={service_id} не найдена.",
        )
    return service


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


@router.post(
    "/",
    response_model=ServiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать услугу",
)
async def create_service(
    data: ServiceCreate,
    db: AsyncSession = Depends(get_db),
) -> ServiceResponse:
    """Создаёт новую услугу с указанными атрибутами."""
    service = Service(
        name=data.name,
        description=data.description,
        duration_minutes=data.duration_minutes,
        price=data.price,
        is_active=data.is_active,
    )
    db.add(service)
    await db.commit()
    await db.refresh(service)
    return ServiceResponse.model_validate(service)


@router.get(
    "/{service_id}",
    response_model=ServiceResponse,
    summary="Услуга по ID",
)
async def get_service(
    service_id: int = Path(..., description="ID услуги"),
    db: AsyncSession = Depends(get_db),
) -> ServiceResponse:
    """Возвращает услугу по ID или HTTP 404, если не найдена."""
    service = await _get_service_or_404(db, service_id)
    return ServiceResponse.model_validate(service)


@router.patch(
    "/{service_id}",
    response_model=ServiceResponse,
    summary="Частично обновить услугу",
)
async def update_service(
    service_id: int = Path(..., description="ID услуги"),
    data: ServiceUpdate = ...,
    db: AsyncSession = Depends(get_db),
) -> ServiceResponse:
    """Частично обновляет поля услуги по ID.

    Возвращает HTTP 404, если услуга не найдена. Передаются только те поля,
    которые нужно изменить.
    """
    service = await _get_service_or_404(db, service_id)
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(service, field, value)
    await db.commit()
    await db.refresh(service)
    return ServiceResponse.model_validate(service)
