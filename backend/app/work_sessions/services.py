import os
from datetime import datetime, time, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from backend.app.work_sessions.models import WorkSession, WorkSessionCreate
from backend.app.work_sessions.ports import WorkSessionRepositoryPort

DEFAULT_APP_TIMEZONE = "America/Argentina/Buenos_Aires"


def _get_app_timezone() -> ZoneInfo:
    tz_name = os.getenv("APP_TIMEZONE", DEFAULT_APP_TIMEZONE).strip()
    return ZoneInfo(tz_name or DEFAULT_APP_TIMEZONE)


class WorkSessionService:
    def __init__(self, repository: WorkSessionRepositoryPort):
        self.repository = repository

    async def get_active_session_id(self, branch_id: int) -> Optional[int]:
        """
        Retrieves the ID of the currently active WorkSession for a given branch.
        """
        return await self.repository.get_active_session_id(branch_id=branch_id)

    async def get_or_create_active_session(
        self, tenant_id: str, branch_id: int, current_dt: Optional[datetime] = None
    ) -> WorkSession:
        """
        Ensures a daily WorkSession exists for the current local date in APP_TIMEZONE.
        Session boundaries (opened_at, closed_at) are stored as naive UTC so they
        align with UTC audit scan_timestamp values without splitting shifts at 21:00.
        """
        if current_dt is None:
            utc_now = datetime.now(timezone.utc)
        elif current_dt.tzinfo is None:
            utc_now = current_dt.replace(tzinfo=timezone.utc)
        else:
            utc_now = current_dt.astimezone(timezone.utc)

        app_tz = _get_app_timezone()
        local_date = utc_now.astimezone(app_tz).date()

        local_start = datetime.combine(local_date, time.min, tzinfo=app_tz)
        # Whole-second precision matches MariaDB DATETIME (no fractional seconds),
        # so the last local second never splits into a second session.
        local_end = datetime.combine(local_date, time(23, 59, 59), tzinfo=app_tz)

        opened_at_utc = local_start.astimezone(timezone.utc).replace(tzinfo=None)
        closed_at_utc = local_end.astimezone(timezone.utc).replace(tzinfo=None)
        target_utc_naive = utc_now.replace(tzinfo=None, microsecond=0)

        session = await self.repository.get_active_session(
            tenant_id=tenant_id, branch_id=branch_id, target_date=target_utc_naive
        )

        if session:
            return session

        new_session = WorkSessionCreate(
            tenant_id=tenant_id,
            branch_id=branch_id,
            opened_at=opened_at_utc,
            closed_at=closed_at_utc,
            status="OPEN",
        )
        return await self.repository.create_session(new_session)
