"""在同一份冻结箔卷快照上核对旧索引与新覆盖索引：卷号与顺序必须完全一致。"""

from sqlalchemy import text

from src.domain.indexes import (
    CANDIDATES, LEGACY, LEGACY_COLUMNS, PRODUCTION_TABLE, SNAPSHOT_TABLE, select_sql,
    snapshot_index,
)


def _fetch(connection, index: str, bindings):
    rows = connection.execute(text(select_sql(SNAPSHOT_TABLE, index, scoped=True)), bindings).all()
    return [[row[0], row[1], row[2]] for row in rows]


def _plan(connection, index: str, trial_id: str):
    statement = text("EXPLAIN " + select_sql(SNAPSHOT_TABLE, index, scoped=True))
    bindings = {"trial_id": trial_id, "machine": 1, "grade": 1,
                "tick_from": 0, "tick_through": 5000, "take": 80}
    row = connection.execute(statement, bindings).mappings().one()
    extra = row["Extra"] or ""
    flags = extra.split("; ")
    return {
        "candidate": index, "chosen_key": row["key"], "rows_estimate": row["rows"],
        "access": row["type"], "filesort": "Using filesort" in flags,
        "covering": "Using index" in flags, "extra": extra,
    }


def compare(connection, trial_id: str, candidate: str, contracts):
    """逐合同对比同一快照上旧索引与新候选索引的取数结果。"""
    if candidate not in CANDIDATES:
        raise ValueError(f"未知候选索引 {candidate}")

    comparisons = []
    passed = True
    for contract in contracts:
        bindings = {"trial_id": trial_id, **{key: contract[key] for key in
                    ("machine", "grade", "tick_from", "tick_through", "take")}}
        legacy = _fetch(connection, snapshot_index(LEGACY), bindings)
        chosen = _fetch(connection, snapshot_index(candidate), bindings)
        same_roll_ids = [row[1] for row in legacy] == [row[1] for row in chosen]
        same_order = legacy == chosen
        if not (same_roll_ids and same_order):
            passed = False
        comparisons.append({
            "code": contract["code"], "contract_id": contract["id"],
            "version": contract["version"], "legacy": legacy, "candidate": chosen,
            "same_roll_ids": same_roll_ids, "same_order": same_order,
        })

    legacy_plan = _plan(connection, snapshot_index(LEGACY), trial_id)
    candidate_plan = _plan(connection, snapshot_index(candidate), trial_id)
    ordered_and_covered = candidate_plan["covering"] and not candidate_plan["filesort"]
    return {
        "passed": passed and ordered_and_covered,
        "roll_ids_match": all(row["same_roll_ids"] for row in comparisons),
        "order_match": all(row["same_order"] for row in comparisons),
        "covering": candidate_plan["covering"],
        "filesort": candidate_plan["filesort"],
        "legacy_plan": legacy_plan,
        "candidate_plan": candidate_plan,
        "legacy_columns": list(LEGACY_COLUMNS),
        "candidate_columns": list(CANDIDATES[candidate]),
        "contracts": comparisons,
    }


def delivery_check(connection, candidate: str, contracts):
    """生效后体检：在真实箔卷表上按序取数并与 Python 独立排序对照。"""
    from src.domain.rolls import expected_from_rows
    from src.repositories.rolls import snapshot

    rows = snapshot()
    results = []
    ok = True
    for contract in contracts:
        observed = connection.execute(
            text(select_sql(PRODUCTION_TABLE, candidate, scoped=False)),
            {key: contract[key] for key in ("machine", "grade", "tick_from", "tick_through", "take")},
        ).all()
        expected = expected_from_rows(rows, contract)
        same = [list(row) for row in observed] == [list(row) for row in expected]
        ok = ok and same
        results.append({"code": contract["code"], "same": same})
    return {"matches_python_order": ok, "contracts": results}
