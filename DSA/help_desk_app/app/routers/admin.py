from fastapi import APIRouter, Depends

from app.core.deps import get_intake_service, get_ticket_service, require_role
from app.schemas.tickets import IntakeResult, TeamStatOut
from app.services.auth_service import CurrentUser
from app.services.intake_service import IntakeService
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/team-stats", response_model=list[TeamStatOut])
async def team_stats(
    user: CurrentUser = Depends(require_role("admin")),
    service: TicketService = Depends(get_ticket_service),
):
    return [dict(r) for r in await service.team_stats(user)]


@router.post("/intake/run", response_model=IntakeResult)
async def run_intake(
    _: CurrentUser = Depends(require_role("admin")),
    intake: IntakeService = Depends(get_intake_service),
):
    tickets, errors, _elapsed = await intake.run_concurrent()
    return IntakeResult(saved_ticket_ids=await intake.save_tickets(tickets), channel_errors=errors)
