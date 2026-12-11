"""Durable project pause shared by the queue and the native Agent."""

from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from lib.db.models.config import SystemSetting

PAUSE_KEY_PREFIX = "production_pause:"
_submission_guard: ContextVar[Callable[[], Awaitable[None]] | None] = ContextVar(
    "production_submission_guard", default=None
)


@contextmanager
def guard_production_submission(guard: Callable[[], Awaitable[None]]) -> Generator[None]:
    token = _submission_guard.set(guard)
    try:
        yield
    finally:
        _submission_guard.reset(token)


async def require_production_submission_allowed() -> None:
    if guard := _submission_guard.get():
        await guard()


class ProductionPausedError(RuntimeError):
    """The project requires an explicit resume before more work may start."""


def pause_exists(project_name):
    return exists().where(SystemSetting.key == PAUSE_KEY_PREFIX + project_name)


async def is_production_paused(db: AsyncSession, project_name: str) -> bool:
    return bool(await db.scalar(select(pause_exists(project_name))))


async def set_production_paused(db: AsyncSession, project_name: str, paused: bool) -> None:
    key = PAUSE_KEY_PREFIX + project_name
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if row is None and paused:
        db.add(SystemSetting(key=key, value="true"))
    elif row is not None and not paused:
        await db.delete(row)
    await db.commit()
