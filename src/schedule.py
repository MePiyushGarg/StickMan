from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")


def scheduled_publish_at(slot: str, now: datetime | None = None) -> datetime:
    """Return the next scheduled public release time as a UTC datetime."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    local_now = now.astimezone(IST)
    if slot == "short-morning":
        publish_at = datetime.combine(local_now.date(), time(9, 0), tzinfo=IST)
        if publish_at <= local_now:
            publish_at += timedelta(days=1)
    elif slot == "short-evening":
        publish_at = datetime.combine(local_now.date(), time(18, 0), tzinfo=IST)
        if publish_at <= local_now:
            publish_at += timedelta(days=1)
    elif slot == "long-weekly":
        days_until_sunday = (6 - local_now.weekday()) % 7
        publish_date = local_now.date() + timedelta(days=days_until_sunday)
        publish_at = datetime.combine(publish_date, time(11, 0), tzinfo=IST)
        if publish_at <= local_now:
            publish_at += timedelta(days=7)
    else:
        raise ValueError(f"Unknown publish slot: {slot}")

    return publish_at.astimezone(timezone.utc)
