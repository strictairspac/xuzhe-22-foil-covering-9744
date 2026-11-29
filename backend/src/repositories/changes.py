"""索引变更单：登记、核对快照、在线切换与失败回退。"""

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from src.constants import Action, ChangeState, TrialState
from src.database import engine
from src.domain.indexes import CANDIDATES, PRODUCTION_TABLE
from src.encoding import checksum, new_id, now_ms
from src.models import (
    contract_versions, contracts, index_binding, index_changes, trial_contracts, trials,
    verifications,
)
from src.repositories.audit import record


SINGLETON = 1


def identity(columns) -> str:
    return checksum(list(columns))


def record_change(target: str, columns, trial_id: str, actor: str):
    """登记变更单。同一目标与同一列集合只建一张；重复提交返回既有单。

    返回 (row, created)。这是重试同一变更幂等的第一道保证。
    """
    digest = identity(columns)
    with engine.begin() as connection:
        existing = connection.execute(
            select(index_changes).where(
                index_changes.c.target == target, index_changes.c.columns_hash == digest,
            )
        ).mappings().first()
        if existing is not None:
            return dict(existing), False
        row = {
            "id": new_id(), "target": target, "columns": list(columns),
            "columns_hash": digest, "trial_id": trial_id, "state": ChangeState.PENDING,
            "attempts": 0, "actor": actor, "created_at_ms": now_ms(),
        }
        try:
            connection.execute(index_changes.insert().values(**row))
        except IntegrityError:
            existing = connection.execute(
                select(index_changes).where(
                    index_changes.c.target == target, index_changes.c.columns_hash == digest,
                )
            ).mappings().one()
            return dict(existing), False
        record(connection, actor, Action.CHANGE_RECORDED, row["id"])
        return row, True


def get(change_id: str):
    with engine.connect() as connection:
        row = connection.execute(
            select(index_changes).where(index_changes.c.id == change_id)
        ).mappings().first()
    return dict(row) if row else None


def list_changes(limit: int, offset: int):
    with engine.connect() as connection:
        rows = connection.execute(
            select(index_changes)
            .order_by(index_changes.c.created_at_ms.desc(), index_changes.c.id.desc())
            .limit(limit).offset(offset)
        ).mappings().all()
    return [dict(row) for row in rows]


# --- 试跑作废与核对有效性 ------------------------------------------------------

def invalidate_trials_for(codes):
    """合同出了新版：引用该编号旧版本（非最新版）的试跑及其核对结论全部作废。"""
    if not codes:
        return []
    with engine.begin() as connection:
        stale = connection.execute(
            select(trial_contracts.c.trial_id).distinct()
            .join(contract_versions, contract_versions.c.id == trial_contracts.c.contract_id)
            .join(contracts, contracts.c.code == contract_versions.c.code)
            .where(
                contract_versions.c.code.in_(codes),
                contract_versions.c.version < contracts.c.latest_version,
            )
        ).scalars().all()
        if stale:
            connection.execute(trials.update().where(trials.c.id.in_(stale))
                               .values(state=TrialState.INVALIDATED))
            connection.execute(verifications.update()
                               .where(verifications.c.trial_id.in_(stale))
                               .values(invalidated=True))
        return list(stale)


def _current_versions(connection, trial_id: str) -> bool:
    """试跑引用的每个合同版本是否仍是该编号的最新版。"""
    rows = connection.execute(
        select(contract_versions.c.code, contract_versions.c.version)
        .join(trial_contracts, trial_contracts.c.contract_id == contract_versions.c.id)
        .where(trial_contracts.c.trial_id == trial_id)
    ).all()
    if not rows:
        return False
    for code, version in rows:
        latest = connection.execute(
            select(contract_versions.c.version).where(contract_versions.c.code == code)
            .order_by(contract_versions.c.version.desc()).limit(1)
        ).scalar_one()
        if latest != version:
            return False
    return True


def _verification_valid(connection, change_id: str, trial_id: str) -> bool:
    row = connection.execute(
        select(verifications.c.id).where(
            verifications.c.change_id == change_id,
            verifications.c.trial_id == trial_id,
            verifications.c.passed.is_(True),
            verifications.c.invalidated.is_(False),
        )
    ).first()
    if row is None:
        return False
    state = connection.execute(select(trials.c.state).where(trials.c.id == trial_id)).scalar_one_or_none()
    return state == TrialState.VERIFIED and _current_versions(connection, trial_id)


def valid_trial_for(connection, change_id: str):
    """返回该变更单当前仍有效的任一核对试跑；合同出新版后旧结论作废，需用新试跑重核。"""
    candidates = connection.execute(
        select(verifications.c.trial_id).where(
            verifications.c.change_id == change_id,
            verifications.c.passed.is_(True),
            verifications.c.invalidated.is_(False),
        )
    ).scalars().all()
    for trial_id in candidates:
        if _verification_valid(connection, change_id, trial_id):
            return trial_id
    return None


def record_verification(change_id: str, trial_id: str, passed: bool, summary: dict, actor: str):
    with engine.begin() as connection:
        existing = connection.execute(
            select(verifications.c.id).where(
                verifications.c.change_id == change_id,
                verifications.c.trial_id == trial_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            connection.execute(verifications.update().where(verifications.c.id == existing).values(
                passed=passed, invalidated=False, summary=summary, created_at_ms=now_ms(),
            ))
        else:
            connection.execute(verifications.insert().values(
                id=new_id(), change_id=change_id, trial_id=trial_id, passed=passed,
                invalidated=False, summary=summary, created_at_ms=now_ms(),
            ))
        connection.execute(index_changes.update().where(index_changes.c.id == change_id).values(
            state=ChangeState.VERIFIED if passed else ChangeState.FAILED,
            finished_at_ms=None if passed else now_ms(),
            error=None if passed else "试跑核对未通过：新旧索引结果不一致或未覆盖",
        ))
        if passed:
            record(connection, actor, Action.CHANGE_VERIFIED, change_id)


def verifications_for(change_id: str):
    with engine.connect() as connection:
        rows = connection.execute(
            select(verifications).where(verifications.c.change_id == change_id)
            .order_by(verifications.c.created_at_ms)
        ).mappings().all()
    return [dict(row) for row in rows]


# --- 在线切换 -----------------------------------------------------------------

def _index_columns(connection, table: str, name: str):
    rows = connection.execute(text(
        "SELECT COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table AND INDEX_NAME = :name "
        "ORDER BY SEQ_IN_INDEX"
    ), {"table": table, "name": name}).all()
    return [row[0] for row in rows]


def _fail(change_id: str, message: str):
    # 若并发请求已切换成功，不得把 ACTIVE 覆盖成 FAILED。
    with engine.begin() as connection:
        connection.execute(index_changes.update().where(
            index_changes.c.id == change_id,
            index_changes.c.state != ChangeState.ACTIVE,
        ).values(
            state=ChangeState.FAILED, finished_at_ms=now_ms(), error=message[:2000],
        ))


def activate(change_id: str) -> dict:
    """核对有效后切换交货检索到已验证的覆盖索引。

    幂等：已是生效单直接返回；索引若已建好则不再重建。
    建索引用在线 DDL，期间旧绑定不变，检索照常走旧索引；
    切换失败时绑定保持旧值，检索自动回退旧索引，可安全重试同一变更。
    """
    # MySQL 具名锁把同一变更单的切换串行化；DDL 的隐式提交不会释放它。
    with engine.connect() as lock:
        acquired = lock.execute(text("SELECT GET_LOCK(:name, 30)"),
                                {"name": f"foil-change-{change_id}"}).scalar_one()
        if not acquired:
            raise TimeoutError("同一变更单正在切换，请稍后重试")
        try:
            return _activate_locked(change_id)
        finally:
            lock.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": f"foil-change-{change_id}"})


def _activate_locked(change_id: str) -> dict:
    change = get(change_id)
    if change is None:
        raise LookupError("变更单不存在")
    if change["state"] == ChangeState.ACTIVE:
        return {"state": ChangeState.ACTIVE, "changed": False, "index_created": False}

    target = change["target"]
    columns = list(change["columns"])
    if columns != list(CANDIDATES.get(target, ())):
        raise ValueError("变更单列集合与已登记候选不一致")

    with engine.begin() as connection:
        valid_trial = valid_trial_for(connection, change_id)
        if valid_trial is None:
            raise PermissionError("变更单没有仍然有效的试跑核对结论")
        connection.execute(index_changes.update().where(index_changes.c.id == change_id).values(
            state=ChangeState.PENDING, attempts=change["attempts"] + 1, error=None,
            finished_at_ms=None,
        ))

    created = False
    try:
        with engine.begin() as connection:
            present = _index_columns(connection, PRODUCTION_TABLE, target)
            if present and present != columns:
                raise RuntimeError(f"索引 {target} 已存在但列不一致：{present}")
            if not present:
                connection.exec_driver_sql(
                    f"ALTER TABLE {PRODUCTION_TABLE} ADD INDEX {target} ({', '.join(columns)}), "
                    "ALGORITHM=INPLACE, LOCK=NONE"
                )
                created = True
    except Exception as error:
        _fail(change_id, f"建索引失败：{error}")
        _discard_if_unbound(target, created)
        raise

    # 上线前在真实箔卷表上按同一批合同再取一次，确认顺序与独立排序一致。
    from src.domain.trial import delivery_check
    from src.repositories.trials import contracts_for

    frozen = contracts_for(valid_trial)
    with engine.connect() as connection:
        post_check = delivery_check(connection, target, frozen)
    if not post_check["matches_python_order"]:
        _fail(change_id, "上线前抽查发现取数顺序与独立排序不一致")
        _discard_if_unbound(target, created)
        raise RuntimeError("新索引上线前抽查未通过，检索继续使用旧索引")

    try:
        with engine.begin() as connection:
            if valid_trial_for(connection, change_id) != valid_trial:
                raise PermissionError("核对结论在切换前失效")
            connection.execute(index_binding.delete().where(index_binding.c.singleton == SINGLETON))
            connection.execute(index_binding.insert().values(
                singleton=SINGLETON, change_id=change_id, target=target,
                columns=columns, updated_at_ms=now_ms(),
            ))
            connection.execute(index_changes.update().where(index_changes.c.id == change_id).values(
                state=ChangeState.ACTIVE, finished_at_ms=now_ms(), error=None,
            ))
            record(connection, change["actor"], Action.CHANGE_ACTIVATED, change_id)
    except Exception as error:
        _fail(change_id, f"切换绑定失败：{error}")
        _discard_if_unbound(target, created)
        raise
    return {"state": ChangeState.ACTIVE, "changed": True, "index_created": created}


def _discard_if_unbound(target: str, created: bool):
    """切换失败回退：只删除本次新建且从未被绑定引用的索引。"""
    if not created:
        return
    try:
        with engine.begin() as connection:
            if connection.execute(
                select(index_binding.c.change_id).where(index_binding.c.target == target)
            ).first() is None:
                connection.exec_driver_sql(f"DROP INDEX {target} ON {PRODUCTION_TABLE}")
    except Exception:
        pass


def active_binding(connection=None):
    """读取生效绑定；可传入已有连接以避免额外建连。"""
    if connection is None:
        with engine.connect() as connection:
            return active_binding(connection)
    row = connection.execute(
        select(index_binding).where(index_binding.c.singleton == SINGLETON)
    ).mappings().first()
    return dict(row) if row else None
