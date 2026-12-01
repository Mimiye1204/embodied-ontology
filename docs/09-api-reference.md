# 09 · 本体 API 参考

> 覆盖三层入口：**Python API**（`src/eo/`，程序化读写与推理）、**CLI**（`src/eo/cli.py`，运维/演示）、**REST API**（`server/app.py`，平台对接）。
> 所有写操作统一经 `OntologyCRUD`（Gate A SHACL）或 `ActionRegistry`（Gate B 受控动作 + 审计）。

## 1. Python API

### 1.1 核心写路径（唯一入口）

| 模块 | 公开接口 | 说明 |
|---|---|---|
| `eo.crud` | `OntologyCRUD` | 本体对象库唯一写路径：`load / create / get / list / update / delete / link / unlink / set_property / unset_property / get_property / get_links / apply / validate / export_jsonld`；每次写 = 补丁浅合并 → SHACL 校验 → 原子提交（失败回滚） |
| | `ValidationError` | Gate A 校验失败（携带结构化 `report.violations`） |
| | `CRUDError` | CRUD 语义错误（未知类型/重复 id/悬空引用等） |

### 1.2 Schema / 图 / 校验

| 模块 | 公开接口 |
|---|---|
| `eo.schema` | `schema_view()`（SchemaView 内省）、`all_classes()`、`all_slots()`、`concrete_classes()`、`link_slots(type)`、`scalar_slots(type)`、`class_slots(type)` |
| `eo.graph` | `GraphStore`（接口）、`MemoryStore`（本地）、`Neo4jStore`（生产，惰性导入 driver）；`eo.graph.loader.load_entities / load_json_file` |
| `eo.shacl` | `validate_entities(entities) -> (bool, str)`、`validate_entities_structured(entities) -> ValidationReport`（focus_node/path/message/severity/source_shape） |
| `eo.jsonld` | `export_jsonld(store, path, types, ids)`、`from_jsonld_document(doc)`、`graph_to_entities(store)`、`validate_jsonld(store)`、`build_context(sv)`（见 docs/08） |

### 1.3 规则引擎（L2 计算层）

| 模块 | 公开接口 | 说明 |
|---|---|---|
| `eo.rules.framework` | `RuleEngine(store, bindings, actions)` | `add_rules / run / explain(s,p) / facts / trace`；正向链固定点 + 优先级 + 证明链回溯 |
| `eo.rules` | `DOMAIN_RULES` / `FAULT_RULES` / `REACHABILITY_RULE` | 三组规则集（规则即数据 `RuleSpec`） |
| | `check_reachability(store, task_id) -> ReachabilityResult` | 任务可达性（能力覆盖 + 健康 + 指派部件树），`verdict ∈ VerdictType` |
| | `part_of_robot / robot_of_part` | 部件归属判断（part_of 树上溯） |
| | `intercept_action(store, task_id) -> [Interception]` | 动作拦截（torque/load/gripper/pose/surface 五维，约束库驱动） |
| | `propagate_fault / propagate_fault_event / root_cause` | 故障正向传播 + 反向根因 |

### 1.4 动作 / 权限 / 诊断

| 模块 | 公开接口 | 说明 |
|---|---|---|
| `eo.actions` | `build_registry(crud, rules, now, sink) -> ActionRegistry` | 装配 6 个受控动作：`task.dispatch / task.reassign / task.cancel / fault.report / knowledge.writeback / entity.create`；`ActionRegistry.execute(name, actor, **params) -> ActionResult`（参数校验 + 目标类型校验 + 自动审计） |
| `eo.permission` | `check_execution_permission(store, task_id, registry) -> ExecutionPermission` | Gate B 三层合成（Link 可达性 + Action 拦截 + 下发权限） |
| `eo.diagnosis` | `receive_dtc(entities, dtc_code) -> DtcDiagnosis` | 接收 DTC → 根因 + 级联告警 + 安全约束判断（critical 阻断 / warning 降级） |
| `eo.obd` | `OBDService(entities)` | 有状态诊断服务：`report(dtc) / clear(dtc) / diagnose()`（多 DTC 合并影响面） |

### 1.5 推理 / 评测 / 调试

| 模块 | 公开接口 |
|---|---|
| `eo.reasoning` | `dependency_closure(store, task_id)`、`fault_impact(...)`、`trace_root_cause(store, symptom_id)` |
| `eo.query_cache` | `cached_reachability / cached_trace_root_cause / cached_dependency_closure`（按图版本号自动失效） |
| `eo.evaluation` | `evaluate(entities, task_ids)`（一致性 + 根因准确交叉验证） |
| `eo.dataset` | `generate_labeled_dataset(entities, ...)`、`export_dataset(...)` |
| `eo.inspect` | `trace_dependency(store, id)`、`classify_faults(store)`（根源故障 vs 派生告警） |
| `eo.consistency` | `check_consistency(store, telemetry, bindings)`（Schema→规则→时序→导出 四层印证） |

### 1.6 视图 / 平台桥接 / 硬件 / 时序

| 模块 | 公开接口 |
|---|---|
| `eo.views` | `build_capability_view(store, robot_id)`、`view_as_jsonld(view)`（docs/05、08） |
| `eo.capability` | `build_capability_dictionary(store, robot_id)`、`validate_field_alignment()`、`alignment_report_text()` |
| `eo.platform` | `build_platform_telemetry(store, ts, bindings, robot_id)`、`build_platform_robot(...)` |
| `eo.hardware` | `build_from_blueprint(bp)`、`load_blueprint(path)`、`generate_entities / generate_registry` |
| `eo.timeseries` | `SqliteTelemetryStore` / `TimescaleTelemetryStore`（`insert/query/last`）；`BindingRegistry(store, ts)`（`read(entity, slot)` 动态属性物化 + `validate_bindings()`） |

### 1.7 编排 / 演示

| 模块 | 公开接口 |
|---|---|
| `eo.flow` | `run_flow(data_path, task_id, dtc) -> [FlowStep]`（完整业务链路一键串联）、`flow_text` |
| `eo.samples` | `run_samples(data_dir) -> [SampleSection]`（故障链路/时序/Action 用例）、`samples_text` |
| `eo.selfcheck` | `run_selfcheck(data_path)`（11 段底座自检）、`print_report` |
| `sim/eosim.engine` | `SimulationEngine(scenario, data_path, outputs)`（仿真运行时：`run / inject_dtc / reachability / intercept / root_cause`） |

## 2. CLI 命令（`python -m eo.cli <cmd>`）

### 2.1 CRUD（经 Gate A）

| 命令 | 示例 |
|---|---|
| `get <id>` | `get eo:robot/ti5` |
| `list [--type T] [--where k=v]` | `list --type Task --where status=pending` |
| `create <entity-json>` | `create '{"id":"eo:object/pen","type":"Object","label":"笔","weight_kg":0.02,"surface":"dry","created_at":"..."}'` |
| `update <id> <patch>` / `set <id> <slot> <value>` / `unset <id> <slot>` | 属性写回 |
| `link <src> <dst> <type>` / `unlink <src> [dst] [--type]` | 关系写回 |
| `delete <id> [--physical]` | 默认软删除（deprecated） |

### 2.2 校验 / 导出

| 命令 | 说明 |
|---|---|
| `validate` | 全量 Gate C 校验 |
| `jsonld-validate [--types] [--ids]` | JSON-LD 输出校验（结构+round-trip+SHACL） |
| `export [--out] [--types] [--ids]` | 导出 JSON-LD（支持过滤切片） |
| `view [--robot] [--jsonld] [--out]` | 能力视图（纯 JSON / JSON-LD） |
| `capability [--robot]` / `align` | 能力字典视图 / 平台字段对齐校验 |

### 2.3 动作 / 权限 / 图查询

| 命令 | 说明 |
|---|---|
| `action-list` / `action <name> <params> [--actor]` | 受控动作清单 / 执行 |
| `intercept <id>` / `permission <id>` | 动作拦截（Gate B）/ 任务执行权限 |
| `path <src> <dst>` | 最短路径查询 |
| `root-cause <id>` / `deps <id>` | 故障根因溯源 / 任务依赖闭包 |
| `inspect <id>` | 调试图查询 + 根源/派生告警分类 |

### 2.4 桥接 / 评测 / 编排

| 命令 | 说明 |
|---|---|
| `platform-telemetry [--robot]` | 本体 → 平台遥测桥接 |
| `hardware-build [--blueprint] [--out]` | 硬件蓝图 → 本体自动生成 |
| `dataset [--tasks] [--modes] [--out]` | 生成带语义标签的数据集 |
| `evaluate [--tasks]` | 故障溯源评测（一致性+根因准确） |
| `dtc <code>` / `obd <codes...>` | 单 DTC 诊断 / 多 DTC 合并诊断 |
| `consistency` | 全链路一致性校验（Schema→规则→时序→导出） |
| `flow [--task] [--dtc]` | 完整业务链路全流程演示 |
| `samples` | 扩充样例演示（故障链路/时序/Action 用例） |

## 3. REST API（`server/app.py`）

启动：`.venv/Scripts/python.exe -m uvicorn server.app:app --host 0.0.0.0 --port 8091`
鉴权：`/internal/*` 走 `X-Internal-Token`（环境变量 `ONTOLOGY_INTERNAL_TOKEN`，默认 `test-ontology-token`；常量时间比对，不匹配 503）。

| 方法 | 路径 | 用途 | 关键返回 |
|---|---|---|---|
| GET | `/healthz` | 健康检查 | `{ok, version, entities}` |
| GET | `/internal/ontology/capability-view?robot_id=` | 能力视图（平台消费） | 能力视图文档 |
| POST | `/internal/ontology/entities` | 本体写（Gate A） | `{ok, version, count}`；非法 422 + 结构化违规 |
| POST | `/internal/ontology/tasks/{task_id:path}/dispatch` | 任务下发（Gate B + 动作 + 审计） | `{ok, messages, audit_log_id}` |
| POST | `/internal/ontology/telemetry` | 细粒度遥测（测点注册表校验） | `{ok, count}`；未注册测点 422 |

> 注意：任务 id 含斜杠（`eo:task/carry-cup`），路径参数用 `:path` 转换器匹配。

### 3.1 请求示例

```bash
# 能力视图
curl -H "X-Internal-Token: test-ontology-token" \
  http://127.0.0.1:8091/internal/ontology/capability-view?robot_id=eo:robot/ti5

# 写实体（Gate A，非法 422）
curl -X POST -H "X-Internal-Token: test-ontology-token" -H "Content-Type: application/json" \
  -d '{"entities":[{"id":"eo:object/pen","type":"Object","label":"笔","weight_kg":0.02,"surface":"dry","created_at":"2026-11-27T10:00:00+08:00"}]}' \
  http://127.0.0.1:8091/internal/ontology/entities

# 下发任务
curl -X POST -H "X-Internal-Token: test-ontology-token" \
  http://127.0.0.1:8091/internal/ontology/tasks/eo:task/carry-cup/dispatch

# 遥测（未注册测点会被 422 拒绝）
curl -X POST -H "X-Internal-Token: test-ontology-token" -H "Content-Type: application/json" \
  -d '{"points":[{"entity_ref":"eo:part/ti5/six-axis-force","metric_code":"force_reading","value":4.0}]}' \
  http://127.0.0.1:8091/internal/ontology/telemetry
```

> 状态：草稿（数据从 `examples/fleet.json` 内存装载，重启即重置）；生产应接 `Neo4jStore` + `TimescaleTelemetryStore`（接口不变，见 README「生产切换清单」）。

## 4. 门（Gate）速查

| 门 | 位置 | 触发 |
|---|---|---|
| Gate A | `eo/crud.py` | 所有写操作（补丁浅合并 → SHACL L0+L1 → 原子提交/回滚） |
| Gate B | `eo/permission.py` | 任务执行权限（可达性 + 拦截 + 下发权限） |
| Gate C | `validate_jsonld` / `crud.validate()` | 导出/终态全量校验 |
| Gate D | 调度侧 | 计划性批量校验（docs/03） |
