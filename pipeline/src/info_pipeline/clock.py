from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def utcnow() -> datetime:
    return datetime.now(UTC)


def japan_today(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(JST).date()
