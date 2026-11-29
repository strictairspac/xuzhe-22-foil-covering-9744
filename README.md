# 斑栖箔纸·防伪箔卷分切检索

基础设施 / 数据库 · 复合覆盖索引与顺序读取 · 小型纯后端服务

斑栖箔纸 12 人分切交货组按产线、验色和位号找箔卷。交货接口有时重复排序、有时回表，并列位号还会打乱留样顺序。班组登记交货查询合同，在拟真箔卷库对照索引，给数据库岗提交变更单。

## 模块

1. 箔卷分切样本库
2. 交货查询合同
3. 覆盖与排序计划核对
4. 候选索引变更单
5. 交货检索与索引切换

## 核心机制

MySQL EXPLAIN 比较按序覆盖、非覆盖及晚置等级三种索引。Python 核验每个候选结果与独立排序一致，并按计划特征记录建议。

候选通过 FORCE INDEX 分别验证，计划行数为估计值。报告包含索引列数，生产采纳需另测写入开销。

交货检索此前只在临时样本上比索引。现在 `foil_rolls` 持久保存箔卷，检索走绑定索引：

- **同数据核对**：试跑冻结当前箔卷库为快照，旧索引与新覆盖索引在同一份数据上取数，
  逐合同核对卷号与顺序；只有完全一致且新索引按序覆盖才算通过。
- **版本作废**：同一合同编号出新版本后，引用旧版本的试跑及核对结论立即作废，不能再据此切换。
- **在线切换**：建索引使用 `ALGORITHM=INPLACE, LOCK=NONE`，切换前检索照常走旧索引；
  建索引后在真实表上按同一批合同再抽检一次，一致才原子更新绑定。
- **失败回退**：建索引或切换失败时绑定保持旧值，检索自动回退 `idx_lookup`；同一变更可重试，
  已建的索引不会重复创建。
- **重试幂等**：变更单按目标与列集合唯一，重复提交返回同一张单；切换已生效时直接返回。
- **生效后取数**：检索按分切序位、卷号排序，直接从新覆盖索引取列，不再回表。

## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18261`。直接后端端口为 `19261`，数据库端口为 `17761`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | MySQL 8.0 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 业务交班剧本

1. 访问 `http://127.0.0.1:18261/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`。用 2,400 卷试切样本跑合同 F-A 与 F-B。F-A 先核对序位并列时的卷号排序，再将覆盖索引推荐和范围估算交给数据库岗。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "roll_count": 2400,
    "lookups": [
      {
        "code": "F-A",
        "machine": 1,
        "grade": 1,
        "tick_from": 12,
        "tick_through": 48,
        "take": 5
      },
      {
        "code": "F-B",
        "machine": 4,
        "grade": 3,
        "tick_from": 30,
        "tick_through": 90,
        "take": 4
      }
    ]
  }
}
```

## 索引切换接口

演示种子已写入 2,400 卷箔卷与合同 F-A、F-B。以下均需 `operator` 或 `admin`，检索仅需登录。

| 方法与路径 | 作用 |
|---|---|
| POST `/api/rolls/register` / `/api/rolls/correct` | 登记新箔卷 / 更正既有箔卷（按卷号，未给字段不变） |
| POST `/api/contracts` | 合同存为新版本；同一编号出新版会作废旧版试跑 |
| POST `/api/trials` | 冻结箔卷快照并核对候选覆盖索引，返回逐合同卷号与顺序比对 |
| GET `/api/trials/{id}` | 查看试跑状态与核对证据 |
| POST `/api/changes` | 登记索引变更单；同目标同列集合重复提交返回同一张 |
| POST `/api/changes/{id}/verify` | 在指定试跑快照上重新核对 |
| POST `/api/changes/{id}/activate` | 在线建索引并切换绑定；失败保留旧索引，可重试 |
| POST `/api/delivery/query` | 交货检索，按分切序位、卷号排序，从生效索引取数 |
| GET `/api/delivery/index` | 查看当前生效绑定与旧索引名 |

```json
{"label": "交班试跑", "contracts": ["F-A", "F-B"]}
```

`POST /api/delivery/query` 的请求体与合同字段一致（`code`、`machine`、`grade`、
`tick_from`、`tick_through`、`take`）。响应中的 `index` 说明本次走的是旧索引还是覆盖索引，
`covering` 表示是否免回表。

## 测试

集成测试需要可写的 MySQL（测试库会被重建），未设置时自动跳过：

```bash
docker compose exec -T backend python -m pytest tests
# 或
FOIL_TEST_DATABASE='mysql+pymysql://root@127.0.0.1:13306/scenario' python -m pytest tests
```

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现；`indexes.py` 定义候选索引，
  `trial.py` 负责同数据核对，`rolls.py` 提供独立排序参考。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取；
  `services/delivery.py` 按绑定选索引，`services/promotion.py` 编排试跑与切换。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表，以及箔卷、合同版本、
  试跑、变更单、核对快照与生效绑定。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
