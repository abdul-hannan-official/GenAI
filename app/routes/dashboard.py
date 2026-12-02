"""API route for real-time dashboard statistics computed from SQLite."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.generation import Generation
from app.schemas.generation import DailyActivityPoint, DashboardStatsResponse
from app.services.text_service import serialize_generation

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get(
    "/stats",
    response_model=DashboardStatsResponse,
    summary="Fetch real generation counts, 7-day activity, and recent records",
)
def get_dashboard_stats(db: Session = Depends(get_db)) -> DashboardStatsResponse:
    """Aggregate live metrics directly from persisted SQLite records."""
    total_text = db.execute(
        select(func.count(Generation.id)).where(Generation.generation_type == "text")
    ).scalar_one()
    total_image = db.execute(
        select(func.count(Generation.id)).where(Generation.generation_type == "image")
    ).scalar_one()
    total = total_text + total_image

    text_pct = round((total_text / total) * 100, 1) if total > 0 else 0.0
    image_pct = round((total_image / total) * 100, 1) if total > 0 else 0.0

    # Build 7-day daily activity breakdown in UTC
    today_utc = datetime.now(timezone.utc).date()
    days = [today_utc - timedelta(days=offset) for offset in range(6, -1, -1)]
    day_buckets: dict[str, dict[str, int]] = {
        day.isoformat(): {"text": 0, "image": 0} for day in days
    }

    window_start = datetime.combine(days[0], datetime.min.time(), tzinfo=timezone.utc)
    window_records = (
        db.execute(select(Generation).where(Generation.created_at >= window_start))
        .scalars()
        .all()
    )

    for rec in window_records:
        rec_dt = rec.created_at
        if rec_dt.tzinfo is None:
            rec_dt = rec_dt.replace(tzinfo=timezone.utc)
        key = rec_dt.astimezone(timezone.utc).date().isoformat()
        if key in day_buckets:
            if rec.generation_type == "text":
                day_buckets[key]["text"] += 1
            elif rec.generation_type == "image":
                day_buckets[key]["image"] += 1

    daily_activity = [
        DailyActivityPoint(
            date=day.isoformat(),
            label=day.strftime("%b %d"),
            text_count=day_buckets[day.isoformat()]["text"],
            image_count=day_buckets[day.isoformat()]["image"],
            total=day_buckets[day.isoformat()]["text"] + day_buckets[day.isoformat()]["image"],
        )
        for day in days
    ]

    recent_records = (
        db.execute(
            select(Generation)
            .order_by(desc(Generation.created_at), desc(Generation.id))
            .limit(6)
        )
        .scalars()
        .all()
    )

    return DashboardStatsResponse(
        total_generations=total,
        total_text_generations=total_text,
        total_image_generations=total_image,
        text_percentage=text_pct,
        image_percentage=image_pct,
        daily_activity=daily_activity,
        recent_generations=[serialize_generation(r) for r in recent_records],
    )
