import asyncio
from datetime import UTC, datetime, timedelta

import procrastinate
from psycopg.errors import DuplicateTable
from sqlalchemy import delete, or_

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.models.tables import Session, WebAuthnChallenge


def create_worker_app() -> procrastinate.App:
    settings = get_settings()
    return procrastinate.App(
        connector=procrastinate.PsycopgConnector(conninfo=settings.effective_psycopg_url)
    )


worker_app = create_worker_app()


@worker_app.periodic(cron="0 * * * *")
@worker_app.task(name="maintenance.cleanup_expired_auth")
async def cleanup_expired_auth(timestamp: int) -> int:
    _ = timestamp
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=24)
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as db:
        res_challenges = await db.execute(
            delete(WebAuthnChallenge)
            .where(WebAuthnChallenge.expires_at < now)
            .returning(WebAuthnChallenge.id)
        )
        res_sessions = await db.execute(
            delete(Session)
            .where(or_(Session.expires_at < cutoff, Session.revoked_at < cutoff))
            .returning(Session.id)
        )
        await db.commit()
    return len(res_challenges.all()) + len(res_sessions.all())


async def _run() -> None:
    async with worker_app.open_async():
        try:
            await worker_app.schema_manager.apply_schema_async()
        except DuplicateTable:
            pass
        await worker_app.run_worker_async()


if __name__ == "__main__":
    asyncio.run(_run())
