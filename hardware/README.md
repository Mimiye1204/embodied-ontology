# 硬件蓝图 → 本体的自动生成（docs/01 §5 方法C）

一份声明式**硬件方案**（YAML/JSON）自动生成：
- **Object**：Robot / BodyPart（部件树）/ Capability / Constraint 实体
- **Link**：`part_of`（children 嵌套）/ `provides_capability`（part.capabilities）/ `has_part`（顶层 parts）/ `constrains`（part.constraints）
- **绑定 Action**：蓝图 `actions:` 声明的动作绑定到内建 handler，产出 ActionRegistry

生成的实体走 **Gate A（SHACL）** 校验，非法蓝图直接拒绝。

## 运行

```bash
.venv/Scripts/python.exe cli.py hardware-build --file hardware/ti5.yaml
# 或程序化：
#   from eo.hardware import build_from_blueprint, load_blueprint
#   crud, registry = build_from_blueprint(load_blueprint("hardware/ti5.yaml"))
```

## 蓝图格式要点

| 段 | 语义 |
|---|---|
| `robot` | 台账（id/serial/model/status）|
| `capabilities` | 能力注册表（部件 capabilities 引用 code）|
| `parts` | 部件树：`children` 嵌套 = part_of；`capabilities` = provides_capability；`constraints` = constrains |
| `actions` | 绑定 Action：`handler` 引用内建动作，`params/targets/target_param` 决定绑定校验 |

部件 id 按树路径生成：`eo:part/<robot_id>/<路径>`（如 `eo:part/ti5/arm/wrist`）。

## 真实 T170C 数据来源

`ti5.yaml` 的关节 DOF 与电机额定扭矩提取自 `D:\Ti` 源码（真实 URDF，非 demo 假值）：

- 关节清单：`Ti5_ROS/TI5_ROS2_v1.0.1/ros2/src/ti5_description/T170C-V1.1-URDF-1.0/config/joint_names_T170C-V1.1-URDF-1.0.yaml`
- 扭矩/限位：`.../urdf/T170C-V1.1-URDF-1.0.csv`（`Limit Effort` 列，单位 Nm）

| 功能部件 | DOF | 电机额定扭矩（Nm） |
|---|---|---|
| 折叠腿（Fold_R/P1/P2/P3） | 4 | 497 / 267 / 267 / 69 |
| 腰（WAIST_Y） | 1 | 69 |
| 左/右臂（肩 P/R/Y + 肘 Y + 腕 P/Y/R） | 7 ×2 | 42 / 42 / 23 / 23 / 8.3 / 3.3 / 3.3 |
| 颈（NECK_Y/P/R） | 3 | 8.3 / 3.3 / 3.3 |
| **整机** | **22** | 3.3 ~ 497 |

> 注意区分两类数值：`torque_limit_nm`（部件槽）存**电机额定输出扭矩**（上表，真实值）；`Constraint(threshold)`（约束槽）存**负载安全限制**（如腕力矩 τ=m·g·l ≤ 0.5 N·m，负载分析值，与电机额定扭矩不同语义，勿混用）。

## 边界

- 硬件蓝图只生成**硬件本体**（机器人/部件/能力/约束）；任务/物体/故障事件/测点等运行时内容不在此列。
- `constraints` 的 `expression` 必填（对应 Schema Constraint.expression required）。
