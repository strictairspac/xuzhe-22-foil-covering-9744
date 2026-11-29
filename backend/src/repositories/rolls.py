from sqlalchemy import select

from src.constants import Action
from src.database import engine
from src.encoding import checksum, new_id, now_ms
from src.models import foil_rolls
from src.repositories.audit import record


ROLL_FIELDS = ("machine", "grade", "cut_tick", "width_mm")


def _keyed(rows):
    known = {}
    for row in rows:
        roll_id = row["roll_id"]
        if roll_id in known:
            raise ValueError(f"卷号 {roll_id} 在同一请求中重复出现")
        known[roll_id] = row
    return known


def register(rows, actor: str):
    """登记新箔卷。已存在的卷号视为错误，避免静默覆盖已有数据。"""
    values = _keyed(rows)
    now = now_ms()
    with engine.begin() as connection:
        existing = set(connection.scalars(
            select(foil_rolls.c.roll_id).where(foil_rolls.c.roll_id.in_(values))
        ))
        if existing:
            raise ValueError(f"卷号已登记：{sorted(existing)}")
        connection.execute(foil_rolls.insert(), [
            {"roll_id": roll_id, **{field: row[field] for field in ROLL_FIELDS},
             "revision": 1, "updated_at_ms": now}
            for roll_id, row in values.items()
        ])
        record(connection, actor, Action.ROLLS_REGISTERED, str(new_id()))
        return {"registered": len(values), "roll_ids": sorted(values)}


def correct(rows, actor: str):
    """更正既有箔卷。卷号必须已存在；未给出的字段保持原值，revision 递增。"""
    values = _keyed(rows)
    now = now_ms()
    with engine.begin() as connection:
        current = {
            row["roll_id"]: row for row in connection.execute(
                select(foil_rolls).where(foil_rolls.c.roll_id.in_(values))
            ).mappings()
        }
        missing = sorted(set(values) - set(current))
        if missing:
            raise ValueError(f"卷号尚未登记：{missing}")
        changed = []
        for roll_id, change in values.items():
            updates = {field: change[field] for field in ROLL_FIELDS if field in change}
            if not updates:
                continue
            connection.execute(foil_rolls.update().where(foil_rolls.c.roll_id == roll_id).values(
                **updates, revision=current[roll_id]["revision"] + 1, updated_at_ms=now,
            ))
            changed.append(roll_id)
        record(connection, actor, Action.ROLLS_CORRECTED, str(new_id()))
        return {"corrected": len(changed), "roll_ids": sorted(changed)}


def snapshot():
    with engine.connect() as connection:
        rows = connection.execute(
            select(foil_rolls).order_by(foil_rolls.c.roll_id)
        ).mappings().all()
    return [dict(row) for row in rows]


def snapshot_checksum(rows) -> str:
    return checksum([
        {field: row[field] for field in ("roll_id", *ROLL_FIELDS)} for row in rows
    ])
