# Docker 一键启动（本体底座最小可用三件套）

**Neo4j 5（本体图） + TimescaleDB/pg15（时序） + 引擎 REST API（FastAPI）**。
不含 PostgreSQL15（业务结构化数据）/ MinIO / Redis —— 那三块当前无代码消费，暂不打包。

## 一键启动

```bash
docker compose up -d --build
```

首次启动会拉取镜像并 build 应用镜像，随后：

| 服务 | 地址 | 说明 |
|---|---|---|
| 引擎 API | http://localhost:8091/healthz | `/internal/ontology/*` 端点 |
| Neo4j Browser | http://localhost:7474 | 账号 `neo4j` / `neo4j-password` |
| TimescaleDB | localhost:5432 | 库 `robot`，账号 `postgres` / `postgres` |

引擎内部自带就绪等待（`eo/bootstrap.py`，120s 重试），会自动：
1. 等待 Neo4j / TimescaleDB 就绪；
2. 执行幂等 DDL（`ddl/neo4j_schema.cypher` + `ddl/timescale_schema.sql`）；
3. 装载本体世界：图空 → 从 `examples/fleet.json` 播种；图非空 → 回读（重启不丢数据）。

## 冒烟验证

```bash
curl -H "X-Internal-Token: test-ontology-token" \
  http://localhost:8091/internal/ontology/capability-view
```

## 停止 / 清空

```bash
docker compose down            # 停止（保留数据卷）
docker compose down -v         # 停止并删除数据卷（重置 Neo4j/Timescale）
```

## 环境变量（app 服务）

| 变量 | 缺省 | 说明 |
|---|---|---|
| `EO_GRAPH_DRIVER` | `memory` | `memory` / `neo4j` |
| `NEO4J_URI` / `NEO4J_USER` / `NEO4J_PASSWORD` / `NEO4J_DATABASE` | bolt://neo4j:7687 等 | Neo4j 连接 |
| `EO_TS_DRIVER` | `sqlite` | `sqlite` / `timescale` |
| `TIMESCALE_DSN` | postgresql://postgres:postgres@timescaledb:5432/robot | 时序连接 |
| `ONTOLOGY_INTERNAL_TOKEN` | `test-ontology-token` | 内部端点鉴权令牌 |
| `ONTOLOGY_SEED` | `examples/fleet.json` | 播种数据文件（图空时） |

## 本地（非 Docker）运行仍是原样

```bash
.venv/Scripts/python.exe -m uvicorn server.app:app --host 0.0.0.0 --port 8091
# 未设 EO_GRAPH_DRIVER/EO_TS_DRIVER 时走 memory + sqlite，行为与之前一致
```
