from sqlalchemy import select

from src.constants import Action, TrialState
from src.database import engine
from src.encoding import new_id, now_ms
from src.models import contract_versions, trial_contracts, trial_rolls, trials
from src.repositories.audit import record
from src.repositories.rolls import snapshot, snapshot_checksum


def create(label: str, actor: str, candidate_name: str, candidate_columns, contracts):
    """冻结当前箔卷库为一份快照，并把参与核对的合同版本存入试跑。"""
    rolls = snapshot()
    if not rolls:
        raise ValueError("箔卷库为空，请先登记箔卷")
    frozen = [{field: row[field] for field in ("roll_id", "machine", "grade", "cut_tick", "width_mm")}
              for row in rolls]
    row = {
        "id": new_id(), "label": label, "actor": actor,
        "roll_set_checksum": snapshot_checksum(rolls), "roll_count": len(rolls),
        "candidate_name": candidate_name, "candidate_columns": list(candidate_columns),
        "state": TrialState.RECORDED, "created_at_ms": now_ms(),
    }
    with engine.begin() as connection:
        connection.execute(trials.insert().values(**row))
        connection.execute(trial_rolls.insert(), [{"trial_id": row["id"], **roll} for roll in frozen])
        connection.execute(trial_contracts.insert(), [
            {"trial_id": row["id"], "contract_id": contract["id"]} for contract in contracts
        ])
        record(connection, actor, Action.TRIAL_RECORDED, row["id"])
    return row


def store_state(trial_id: str, state: str, evidence):
    with engine.begin() as connection:
        connection.execute(trials.update().where(trials.c.id == trial_id).values(
            state=state, evidence=evidence, finished_at_ms=now_ms(),
        ))


def contracts_for(trial_id: str):
    """取试跑冻结时使用的合同版本。版本今后再加也不会替换这里的行。"""
    with engine.connect() as connection:
        rows = connection.execute(
            select(contract_versions)
            .join(trial_contracts, trial_contracts.c.contract_id == contract_versions.c.id)
            .where(trial_contracts.c.trial_id == trial_id)
            .order_by(contract_versions.c.code)
        ).mappings().all()
    return [dict(row) for row in rows]


def list_trials(limit: int, offset: int):
    with engine.connect() as connection:
        rows = connection.execute(
            select(trials).order_by(trials.c.created_at_ms.desc(), trials.c.id.desc())
            .limit(limit).offset(offset)
        ).mappings().all()
    return [dict(row) for row in rows]


def get(trial_id: str):
    with engine.connect() as connection:
        row = connection.execute(select(trials).where(trials.c.id == trial_id)).mappings().first()
    return dict(row) if row else None
