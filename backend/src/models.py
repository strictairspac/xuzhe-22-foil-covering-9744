from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, ForeignKey, Index, Integer, MetaData, String, Table, Text,
    UniqueConstraint,
)


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("email", String(160), primary_key=True),
    Column("role", String(16), nullable=False),
    Column("password_hash", String(256), nullable=False),
)
inputs = Table(
    "input_batches", metadata,
    Column("id", String(36), primary_key=True),
    Column("label", String(100), nullable=False),
    Column("owner", String(160), ForeignKey("users.email"), nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("is_demo", Boolean, nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
)
runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("input_id", String(36), ForeignKey("input_batches.id"), nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Column("finished_at_ms", BigInteger),
    Column("attempts", Integer, nullable=False),
    Column("claim", String(36)),
    Column("lease_at_ms", BigInteger),
    Column("error", Text),
    Index("runs_claim_order", "status", "created_at_ms"),
)
results = Table(
    "run_evidence", metadata,
    Column("run_id", String(36), ForeignKey("runs.id"), primary_key=True),
    Column("checksum", String(64), nullable=False),
    Column("evidence", JSON, nullable=False),
)
audits = Table(
    "audit_events", metadata,
    Column("id", String(36), primary_key=True),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("action", String(24), nullable=False),
    Column("subject", String(36), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Index("audit_created", "created_at_ms"),
)

# 持久箔卷库：交货检索的真实数据来源。登记与更正都写入此表。
foil_rolls = Table(
    "foil_rolls", metadata,
    Column("roll_id", Integer, primary_key=True),
    Column("machine", Integer, nullable=False),
    Column("grade", Integer, nullable=False),
    Column("cut_tick", Integer, nullable=False),
    Column("width_mm", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("updated_at_ms", BigInteger, nullable=False),
    # 旧索引：按产线、验色、分切序位、卷号排序，但不覆盖宽度，需要回表。
    Index("idx_lookup", "machine", "grade", "cut_tick", "roll_id"),
)

# 合同主表：锁住最新版本号，保证同一编号的版本递增。
contracts = Table(
    "contracts", metadata,
    Column("code", String(16), primary_key=True),
    Column("latest_version", Integer, nullable=False),
)

# 合同版本：字段一经写入即冻结；同一编号出新版会作废旧版本上的试跑结论。
contract_versions = Table(
    "contract_versions", metadata,
    Column("id", String(36), primary_key=True),
    Column("code", String(16), ForeignKey("contracts.code"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("machine", Integer, nullable=False),
    Column("grade", Integer, nullable=False),
    Column("tick_from", Integer, nullable=False),
    Column("tick_through", Integer, nullable=False),
    Column("take", Integer, nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    UniqueConstraint("code", "version", name="contract_version_uq"),
    Index("contract_version_lookup", "code", "version"),
)

# 试跑：创建时冻结一份箔卷快照，新旧索引都在这同一份数据上核对卷号与顺序。
trials = Table(
    "trials", metadata,
    Column("id", String(36), primary_key=True),
    Column("label", String(100), nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("roll_set_checksum", String(64), nullable=False),
    Column("roll_count", Integer, nullable=False),
    Column("candidate_name", String(64), nullable=False),
    Column("candidate_columns", JSON, nullable=False),
    Column("state", String(16), nullable=False),
    Column("evidence", JSON),
    Column("created_at_ms", BigInteger, nullable=False),
    Column("finished_at_ms", BigInteger),
)

trial_rolls = Table(
    "trial_rolls", metadata,
    Column("trial_id", String(36), ForeignKey("trials.id"), primary_key=True),
    Column("roll_id", Integer, primary_key=True),
    Column("machine", Integer, nullable=False),
    Column("grade", Integer, nullable=False),
    Column("cut_tick", Integer, nullable=False),
    Column("width_mm", Integer, nullable=False),
    # 同一份快照上并列比较：旧索引回表，新索引覆盖宽度。
    Index("trial_idx_idx_lookup", "trial_id", "machine", "grade", "cut_tick", "roll_id"),
    Index("trial_idx_idx_cover", "trial_id", "machine", "grade", "cut_tick", "roll_id", "width_mm"),
)

trial_contracts = Table(
    "trial_contracts", metadata,
    Column("trial_id", String(36), ForeignKey("trials.id"), primary_key=True),
    Column("contract_id", String(36), ForeignKey("contract_versions.id"), primary_key=True),
)

# 索引变更单：columns 与 columns_hash 创建时冻结；同目标同列集合只保留一张单。
index_changes = Table(
    "index_changes", metadata,
    Column("id", String(36), primary_key=True),
    Column("target", String(64), nullable=False),
    Column("columns", JSON, nullable=False),
    Column("columns_hash", String(64), nullable=False),
    Column("trial_id", String(36), ForeignKey("trials.id"), nullable=False),
    Column("state", String(16), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Column("finished_at_ms", BigInteger),
    Column("error", Text),
    UniqueConstraint("target", "columns_hash", name="index_change_identity_uq"),
    Index("index_change_order", "created_at_ms", "id"),
)

# 核对快照：某变更单在指定试跑上的新旧索引比对结论；试跑作废时同步作废。
verifications = Table(
    "verifications", metadata,
    Column("id", String(36), primary_key=True),
    Column("change_id", String(36), ForeignKey("index_changes.id"), nullable=False),
    Column("trial_id", String(36), ForeignKey("trials.id"), nullable=False),
    Column("passed", Boolean, nullable=False),
    Column("invalidated", Boolean, nullable=False),
    Column("summary", JSON, nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Index("verification_change", "change_id", "trial_id"),
)

# 当前生效绑定：只有一行。变更单成功切换后更新；检索按此选索引，缺失时回退旧索引。
index_binding = Table(
    "index_binding", metadata,
    Column("singleton", Integer, primary_key=True),
    Column("change_id", String(36), ForeignKey("index_changes.id"), nullable=False),
    Column("target", String(64), nullable=False),
    Column("columns", JSON, nullable=False),
    Column("updated_at_ms", BigInteger, nullable=False),
)
