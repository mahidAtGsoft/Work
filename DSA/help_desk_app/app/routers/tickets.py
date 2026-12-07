from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.core.deps import get_current_user, get_ticket_service, require_role
from app.schemas.tickets import INT32_MAX, EventOut, ServeRequest, TicketCreate, TicketOut
from app.services.auth_service import CurrentUser
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/tickets", tags=["tickets"])

TicketId = Path(gt=0, le=INT32_MAX)


@router.get("", response_model=list[TicketOut])
async def list_tickets(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
):
    return [dict(r) for r in await service.list_tickets(user, limit, offset)]


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    body: TicketCreate,
    user: CurrentUser = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
):
    ticket_id = await service.create_ticket(body.customer_id, body.issue, created_by=user.id)
    return dict(await service.get_ticket(user, ticket_id))


@router.get("/{ticket_id}", response_model=TicketOut)
async def get_ticket(
    ticket_id: int = TicketId,
    user: CurrentUser = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
):
    return dict(await service.get_ticket(user, ticket_id))


@router.get("/{ticket_id}/events", response_model=list[EventOut])
async def ticket_events(
    ticket_id: int = TicketId,
    user: CurrentUser = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
):
    return [dict(r) for r in await service.get_events(user, ticket_id)]


@router.post("/{ticket_id}/resolve", status_code=status.HTTP_204_NO_CONTENT)
async def resolve_ticket(
    ticket_id: int = TicketId,
    user: CurrentUser = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
):
    await service.resolve_ticket(user, ticket_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{ticket_id}/serve", status_code=status.HTTP_204_NO_CONTENT)
async def serve_ticket(
    body: ServeRequest,
    ticket_id: int = TicketId,
    user: CurrentUser = Depends(require_role("admin")),
    service: TicketService = Depends(get_ticket_service),
):
    await service.serve_ticket(user, ticket_id, body.agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
