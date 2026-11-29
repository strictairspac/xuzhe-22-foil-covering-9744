"""交货检索：切换期间与失败回退都由绑定决定，调用方无感。

- 绑定存在且声明的覆盖索引确实在库中：走新覆盖索引，锁列并直接取数。
- 绑定缺失、或目标索引丢失/列不一致：回退旧索引，检索照常可用。
"""

import logging

from sqlalchemy import text

from src.database import engine
from src.domain.indexes import LEGACY, PRODUCTION_TABLE, select_sql
from src.repositories import changes


logger = logging.getLogger(__name__)


def _index_columns(connection, table: str, name: str):
    rows = connection.execute(text(
        "SELECT COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table AND INDEX_NAME = :name "
        "ORDER BY SEQ_IN_INDEX"
    ), {"table": table, "name": name}).all()
    return [row[0] for row in rows]


def choose_index(connection, binding):
    """返回 (index_name, covering)。绑定不可用时回退旧索引。"""
    if binding is not None:
        present = _index_columns(connection, PRODUCTION_TABLE, binding["target"])
        if present == list(binding["columns"]):
            return binding["target"], True
        logger.warning("Index binding %s unusable; falling back to %s", binding["target"], LEGACY)
    return LEGACY, False


def lookup(contract):
    statement_bindings = {
        "machine": contract.machine, "grade": contract.grade,
        "tick_from": contract.tick_from, "tick_through": contract.tick_through,
        "take": contract.take,
    }
    with engine.connect() as connection:
        index, covering = choose_index(connection, changes.active_binding(connection))
        rows = connection.execute(
            text(select_sql(PRODUCTION_TABLE, index, scoped=False)), statement_bindings
        ).all()
    return {
        "code": contract.code,
        "index": index,
        "covering": covering,
        "rolls": [{"cut_tick": row[0], "roll_id": row[1], "width_mm": row[2]} for row in rows],
        "ordered_by": ["cut_tick", "roll_id"],
    }
