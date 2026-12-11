# 部署到实机 · 阶段一 + 阶段二（遥测接入，缓控制闭环）

架构：**本体引擎跑在独立 x86 服务器**，**机器人 ROS2 工控机跑桥接节点**，通过 HTTP 上报遥测。

```
┌─ 机器人工控机（ARM Linux，已有 ROS2 Humble）──────────┐
│  joint_manager  ──ti5/jointstate_list──▶  桥接节点     │
│  hand_manager    ──ti5/hand_state────▶  ros2_telemetry_bridge.py
│                                                    │   │
└────────────────────────────────────────────────────┘   │ HTTP POST /internal/ontology/telemetry
                                                        ▼
┌─ x86 服务器 ──────────────────────────────────────────────┐
│  Docker：本体引擎(FastAPI:8091) + Neo4j + TimescaleDB     │
└────────────────────────────────────────────────────────────┘
```

---

## 一、x86 服务器部署本体引擎（Docker，已就绪）

在 x86 Linux 服务器上（装好 Docker + Docker Compose）：

```bash
git clone https://github.com/Mimiye1204/embodied-ontology.git
cd embodied-ontology
# 生产化：改密码 + 令牌
#   编辑 docker-compose.yml：NEO4J_PASSWORD、POSTGRES_PASSWORD
#   编辑 ONTOLOGY_INTERNAL_TOKEN（与桥接配置 token 一致）
docker compose up -d --build
curl -H "X-Internal-Token: <token>" http://localhost:8091/healthz
```

> 注意：若服务器在公网/内网被工控机访问，需开放 8091 端口，且**务必改默认令牌和数据库密码**。

---

## 二、工控机部署桥接节点

### 前置（工控机已有）
- ROS2 Humble（`/opt/ros/humble`）
- 已编译的 ti5_control / ti5_hand 包（`joint_manager`、`hand_manager` 已在跑，topic 有数据）
- Python3 + `rclpy`（ROS2 自带）+ `pyyaml`

### 步骤

```bash
# 1. 把 bridge/ 目录拷到工控机（scp / U盘 / git）
# 2. source ROS2 环境 + 工作空间
source /opt/ros/humble/setup.bash
source ~/你的工作空间/install/setup.bash

# 3. 改映射配置：把 ontology_url 改成 x86 服务器实际 IP，token 对齐
vim bridge_config.yaml

# 4. 跑桥接节点
python3 ros2_telemetry_bridge.py --config bridge_config.yaml
```

### 验证

```bash
# 工控机端：确认 topic 有数据
ros2 topic echo /ti5/jointstate_list --once

# x86 服务器端：查本体时序库收到数据
curl -H "X-Internal-Token: <token>" \
  "http://localhost:8091/internal/ontology/telemetry?metric=joint_angle"
```

---

## 三、接真实数据前，本体需要补两块数据（关键）

桥接节点现在把关节角映射到**功能分组**（waist/fold-leg/arm/neck），因为本体部件树还没细化到单关节。要接真实数据、让每个关节独立可观测，需要：

1. **细化部件树**：把 `hardware/ti5.yaml` 的部件树从 5 个功能分组，细化到 22 个关节（每个关节一个 BodyPart，带 dof / torque_limit_nm，值从 `robot_joint_config.yaml` 的 gear_ratio 和 URDF 的 Limit Effort 取）。
2. **补测点注册表**：为新增的关节测点 + 手部测点建 `TelemetryMetric`：
   - `joint_angle`（已有，需把 measures 指向各关节）
   - `finger_angle`（手部，新增）
   - `hand_connected`（手部连接，新增）

> 这两块正是《本体数据采集清单.xlsx》里「BodyPart 部件树」和「TelemetryMetric 测点注册表」两个高/中优先级条目。细化后，桥接配置里的 `joint_id_to_entity` 改成关节级 id 即可。

---

## 四、阶段三（故障接入）的埋点已留好

桥接节点已在 `on_jointstate` 里监听 `status != 0`（关节故障/报警），当前只打日志。接阶段三时，把这里改成调用本体 `/internal/ontology/faults`（按 FaultMode 注入），即可让 CAN 上报的关节故障自动进本体的故障传播链路。

---

## 五、安全提醒

- 本阶段只做**只读遥测接入**，桥接节点不向机器人下发任何指令（控制闭环已缓）。
- 生产环境务必改：`token`、Neo4j 密码、TimescaleDB 密码。
- 工控机与 x86 服务器建议在同一内网，或用 VPN 打通。
