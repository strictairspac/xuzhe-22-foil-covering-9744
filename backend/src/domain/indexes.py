"""候选索引定义与交货检索语句构造。

索引名与列集合集中在此，外部只能按候选名引用，避免把请求内容拼进
DDL 或 FORCE INDEX。落库的覆盖索引列在创建变更单时冻结。
"""

LEGACY = "idx_lookup"
LEGACY_COLUMNS = ("machine", "grade", "cut_tick", "roll_id")

# 已验证的覆盖索引：排序键列之后带 width_mm，检索无需回表。
CANDIDATES = {
    "idx_cover": ("machine", "grade", "cut_tick", "roll_id", "width_mm"),
}

PRODUCTION = {LEGACY: LEGACY_COLUMNS, **CANDIDATES}

SNAPSHOT_TABLE = "trial_rolls"
PRODUCTION_TABLE = "foil_rolls"

PROJECTION = "cut_tick, roll_id, width_mm"
ORDER = "cut_tick, roll_id"


def snapshot_index(name: str) -> str:
    """试跑快照上的实际索引名，以 trial_id 为前导列保证同快照读取。"""
    if name not in PRODUCTION:
        raise ValueError(f"未知索引 {name}")
    return f"trial_idx_{name}"


def snapshot_columns(name: str):
    return ("trial_id", *PRODUCTION[name])


def legacy_name() -> str:
    return LEGACY


def candidate_columns(name: str):
    return CANDIDATES.get(name)


def select_sql(table: str, index: str, scoped: bool) -> str:
    predicate = "machine=:machine AND grade=:grade AND cut_tick BETWEEN :tick_from AND :tick_through"
    if scoped:
        predicate = "trial_id=:trial_id AND " + predicate
    return (
        f"SELECT {PROJECTION} FROM {table} FORCE INDEX ({index}) "
        f"WHERE {predicate} ORDER BY {ORDER} LIMIT :take"
    )
