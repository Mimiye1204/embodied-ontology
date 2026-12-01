# 08 · JSON-LD 全域交换格式规范

> 实现：`src/eo/jsonld/`（`context.py` / `exchange.py` / `validate.py`）
> 定位：JSON-LD 是本体在「图库（Neo4j）↔ 平台 ↔ 仿真 ↔ 时序取证」之间交换的**唯一中立格式**。
> 任何消费者（Go 后端 / 平台 / 仿真）只需实现本规范的解析，即可读入语义无损的本体。

## 1. 设计原则

| 原则 | 落地 |
|---|---|
| Schema 驱动 | `@context` 由 LinkML Schema 自动推导，改 Schema 一处、术语映射全跟随 |
| 双向无损 | 导出 → 导入 round-trip，实体 id 集一致（`validate_jsonld` 锁定） |
| 语义自描述 | 文档自带 `@context` + 类型注入，消费者无需外部 Schema 也能解析 |
| 三库一致 | 类型映射与 Neo4j / TimescaleDB 对齐（docs/02 §6 总表） |
| 版本双轨 | `exchange_version`（序列化契约）与 `ontology_version`（本体语义）解耦 |

## 2. 文档结构

```json
{
  "@context": { ... },
  "exchange_version": "1.0",
  "ontology_version": "1.1.0",
  "@graph": [ { "id": "eo:robot/ti5", "type": "Robot", ... }, ... ]
}
```

- **`@context`**：术语 → IRI 映射（§3）。
- **`exchange_version`**：JSON-LD 序列化契约版本（当前 `1.0`），与本体 Schema 版本解耦——解析层看它。
- **`ontology_version`**：来源本体的 Schema 版本（读 `schema.version`，当前 `1.1.0`）——语义层看它。
- 两个版本字段只挂在文档节点，**不进 `@graph`**，不影响 round-trip 与实体计数。

## 3. @context 自动推导（`build_context`）

由 `SchemaView` 推导，规则：

| 术语 | 映射 |
|---|---|
| 前缀（`eo:` 等） | 取 Schema `prefixes` 的 IRI |
| `@vocab` | `default_prefix` 的 IRI（缺省即 `eo:`） |
| `id` / `type` | 关键字别名 → `@id` / `@type` |
| Link 槽（range 指向类） | `{ "@id": "eo:<slot>", "@type": "@id" }`（值按 IRI 解释） |
| datetime 槽（含 `typeof: datetime` 的自定义类型） | `{ "@id": "eo:<slot>", "@type": "xsd:dateTime" }` |
| 其余标量槽 | `"eo:<slot>"`（字符串） |

能力视图用 `build_context(schema_view("capability_view.yaml"))` 推导其独立 @context。

## 4. 实体表示

- 节点 → `{ "id": <紧凑 IRI>, "type": <类名>, <标量槽>..., <Link 槽>: <目标 id | [目标 id...]> }`
- **Link 槽聚合**：出边按槽名聚合；单值拍平为标量，多值为数组。
- **id 用紧凑 IRI**（`eo:robot/ti5`），完整 IRI 由 @context 展开。
- 空槽不写（不写 `null`）。

## 5. 类型映射（LinkML → XSD）

| LinkML | XSD / JSON |
|---|---|
| `count` | `xsd:integer` |
| 数值类型（`mass_kg` 等） | `xsd:double` |
| `boolean` | `xsd:boolean` |
| `string` | `xsd:string` |
| `timestamp`（`typeof: datetime`） | `xsd:dateTime`（round-trip 归一为 ISO-8601 字符串） |
| 枚举 | `xsd:string`（`sh:in` 约束保证取值合法） |
| Link 槽 | IRI 引用（`@type: @id`） |

## 6. round-trip 无损

`export_jsonld`（图 → JSON-LD）与 `from_jsonld_document`（JSON-LD → 实体）互为逆：

- 导出走 `graph_to_entities`：标量槽直接并入、Link 槽由边重建。
- 导入走 **RDF 中介**（rdflib 解析 JSON-LD → 按槽 IRI 反查实体），保证语义级保真而非纯文本拷贝。
- 时间戳在导入侧归一为 ISO-8601 字符串（`datetime.isoformat()`），消除时区序列化歧义。

`validate_jsonld` 校验：结构完整（@context/@graph）→ 可解析为 RDF → round-trip 重导入 → 重导入实体过 SHACL → 原始 id 集 == 重导入 id 集。

## 7. 过滤切片

`export_jsonld(store, types=..., ids=...)` 支持聚焦导出：

- `types=[...]`：只导出指定 ObjectType。
- `ids=[...]`：只导出指定实体 + **其一跳直接引用**（Link 槽目标），保证切片自洽（引用不悬空）。

CLI：`cli.py export --types Task --ids eo:task/grasp-egg`。

## 8. 能力视图 JSON-LD（`view_as_jsonld`）

能力视图（docs/05）除纯 JSON 外可输出 JSON-LD 形态：

- `@context` 由 `capability_view.yaml` 独立推导。
- 嵌套对象（robots/capabilities/constraints/active_faults/metrics）注入 `type`（如 `CapabilityEntry`），满足 JSON-LD 嵌套节点需 `@type` 的要求。
- 根节点 `type: CapabilityView`。

## 9. TelemetryPoint 交换（ADR-7 边界）

高频测点值**不落图库**（只进 TimescaleDB）。`TelemetryPoint` 类仅在「故障取证等小窗口」场景以 JSON-LD 交换：`entity_ref`（外键 → 实体）+ `metric_code` + `value` + `time`，作为时序库与图库之间的逻辑外键载体。

## 10. 版本契约

| 版本字段 | 当前值 | 语义 | 变更影响 |
|---|---|---|---|
| `exchange_version` | `1.0` | 序列化契约 | 变 = 解析层需升级 |
| `ontology_version` | `1.1.0` | 本体语义契约 | 变 = 消费者需检查术语/槽兼容（docs/07 契约登记） |

消费者加载时应**同时校验两者**：exchange_version 决定「能否解析」，ontology_version 决定「解析后能否正确理解语义」。
