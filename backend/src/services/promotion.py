"""试跑与变更单的业务流程。"""

import logging

from src.constants import TrialState
from src.database import engine
from src.domain.indexes import CANDIDATES, candidate_columns
from src.domain.trial import compare
from src.repositories import changes, contracts, trials


logger = logging.getLogger(__name__)


def run_trial(payload, actor: str):
    """冻结一份快照并立即核对。同一份快照上新旧索引都取数比对。"""
    codes = list(payload.contracts)
    by_code = {row["code"]: row for row in contracts.latest_versions(codes)}
    missing = [code for code in codes if code not in by_code]
    if missing:
        raise LookupError(f"合同编号未登记：{sorted(missing)}")

    candidate = payload.candidate or "idx_cover"
    columns = candidate_columns(candidate)
    if columns is None:
        raise ValueError(f"未知候选索引 {candidate}")

    frozen = [by_code[code] for code in codes]
    trial = trials.create(payload.label, actor, candidate, columns, frozen)

    with engine.connect() as connection:
        summary = compare(connection, trial["id"], candidate, frozen)

    state = TrialState.VERIFIED if summary["passed"] else TrialState.RECORDED
    trials.store_state(trial["id"], state, summary)
    return {**trial, "state": state, "evidence": summary}


def record_change(payload, actor: str):
    trial = trials.get(payload.trial_id)
    if trial is None:
        raise LookupError("试跑不存在")
    if trial["state"] != TrialState.VERIFIED:
        raise ValueError("试跑尚未通过核对，不能登记变更单")
    if trial["candidate_name"] != payload.target:
        raise ValueError("变更目标与试跑候选索引不一致")
    row, created = changes.record_change(
        payload.target, CANDIDATES[payload.target], payload.trial_id, actor,
    )
    if created:
        # 试跑已在同一份快照上核对过，落成变更单的核对快照供切换前复核。
        changes.record_verification(
            row["id"], payload.trial_id, True, trial["evidence"], actor,
        )
        row = changes.get(row["id"])
    return row, created


def verify_change(change_id: str, trial_id: str, actor: str):
    """在指定试跑快照上再次核对变更单。若试跑已作废或合同已出新版则拒绝。"""
    change = changes.get(change_id)
    if change is None:
        raise LookupError("变更单不存在")
    trial = trials.get(trial_id)
    if trial is None:
        raise LookupError("试跑不存在")
    if trial["candidate_name"] != change["target"]:
        raise ValueError("试跑候选索引与变更目标不一致")
    if trial["state"] != TrialState.VERIFIED:
        raise ValueError("试跑已作废或尚未通过核对")

    frozen = trials.contracts_for(trial_id)
    with engine.connect() as connection:
        summary = compare(connection, trial_id, change["target"], frozen)
    passed = summary["passed"] and summary["roll_ids_match"] and summary["order_match"]
    changes.record_verification(change_id, trial_id, passed, summary, actor)
    return changes.get(change_id)


def activate(change_id: str):
    return changes.activate(change_id)
