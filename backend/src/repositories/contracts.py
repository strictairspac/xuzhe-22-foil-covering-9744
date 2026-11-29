from sqlalchemy import and_, func, select

from src.constants import Action
from src.database import engine
from src.encoding import new_id, now_ms
from src.models import contract_versions, contracts
from src.repositories.audit import record


def _latest_query():
    newest = select(
        contract_versions.c.code,
        func.max(contract_versions.c.version).label("version"),
    ).group_by(contract_versions.c.code).subquery()
    return select(contract_versions).join(newest, and_(
        contract_versions.c.code == newest.c.code,
        contract_versions.c.version == newest.c.version,
    ))


def version(contract, actor: str):
    """把合同存成新版本。最新版号在 contracts 行锁内递增，避免并发跳号。"""
    with engine.begin() as connection:
        head = connection.execute(
            select(contracts.c.latest_version).where(contracts.c.code == contract.code).with_for_update()
        ).scalar_one_or_none()
        if head is None:
            connection.execute(contracts.insert().values(code=contract.code, latest_version=1))
            number, previous = 1, None
        else:
            number, previous = head + 1, head
            connection.execute(contracts.update().where(contracts.c.code == contract.code)
                               .values(latest_version=number))
        row = {
            "id": new_id(), "code": contract.code, "version": number,
            "machine": contract.machine, "grade": contract.grade,
            "tick_from": contract.tick_from, "tick_through": contract.tick_through,
            "take": contract.take, "actor": actor, "created_at_ms": now_ms(),
        }
        connection.execute(contract_versions.insert().values(**row))
        record(connection, actor, Action.CONTRACT_VERSIONED, row["id"])
        return row, previous


def latest_versions(codes):
    if not codes:
        return []
    with engine.connect() as connection:
        rows = connection.execute(
            _latest_query().where(contract_versions.c.code.in_(codes))
            .order_by(contract_versions.c.code)
        ).mappings().all()
    return [dict(row) for row in rows]


def latest_by_code(code: str):
    with engine.connect() as connection:
        return connection.execute(
            select(contract_versions)
            .where(contract_versions.c.code == code)
            .order_by(contract_versions.c.version.desc()).limit(1)
        ).mappings().first()


def read(contract_id: str):
    with engine.connect() as connection:
        return connection.execute(
            select(contract_versions).where(contract_versions.c.id == contract_id)
        ).mappings().first()
