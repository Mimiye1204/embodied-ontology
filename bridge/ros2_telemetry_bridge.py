# -*- coding: utf-8 -*-
"""ROS2 → 具身本体论引擎 · 遥测桥接节点（阶段二：遥测接入，缓控制闭环）。

订阅 T170C 的关节状态与手部状态 topic，映射成本体测点 (entity_ref, metric_code, value)，
批量 POST 到本体引擎 /internal/ontology/telemetry（写入 TimescaleDB）。

真实 topic（来源 ti5_control/README.md 与 robot_joint_config.yaml）：
  - 发布 `ti5/jointstate_list`  (ti5_control/msg/JointStateList)
       states[].joint_id : int32   = app_id（M16=16 ... 见映射配置）
       states[].radian   : float64 = 当前关节角度（弧度）
       states[].status   : int32   = 0 正常 / 非 0 故障或报警（阶段三故障接入埋点）
  - 发布 `ti5/hand_state`     (ti5_hand/msg/HandState)
       hand_name / is_connected / fingers[].finger_id / fingers[].angle

运行（工控机 ARM Linux，先 source ROS2 环境）：
  source /opt/ros/humble/setup.bash
  source <你的工作空间>/install/setup.bash
  python3 ros2_telemetry_bridge.py --config bridge_config.yaml

依赖：rclpy + ti5_control / ti5_hand 的 msg（已随机器人工作空间编译）。
仅用标准库 urllib 上报，无需额外 pip 依赖。
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.request
from typing import Any, Dict, List

import rclpy
from rclpy.node import Node

from ti5_control.msg import JointStateList
from ti5_hand.msg import HandState


def load_config(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        import yaml
        return yaml.safe_load(f)


class TelemetryBridge(Node):
    def __init__(self, cfg: Dict[str, Any]) -> None:
        ns = (cfg.get("namespace") or "").rstrip("/")
        node_name = (ns.strip("/") + "_telemetry_bridge") if ns else "telemetry_bridge"
        super().__init__(node_name)
        self.cfg = cfg
        self.buffer: List[Dict[str, Any]] = []
        self.lock = threading.Lock()

        joint_topic = ns + "/ti5/jointstate_list" if ns else "ti5/jointstate_list"
        hand_topic = ns + "/ti5/hand_state" if ns else "ti5/hand_state"

        self.create_subscription(JointStateList, joint_topic, self.on_jointstate, 10)
        self.create_subscription(HandState, hand_topic, self.on_handstate, 10)
        self.create_timer(float(cfg.get("flush_interval", 1.0)), self.flush)
        self.get_logger().info(
            f"桥接启动：joint={joint_topic} hand={hand_topic} → "
            f"{cfg['ontology_url']}/internal/ontology/telemetry")

    # ---------------------------------------------------------------- 回调
    def on_jointstate(self, msg: JointStateList) -> None:
        id2name = self.cfg.get("joint_id_to_name", {})
        id2entity = self.cfg.get("joint_id_to_entity", {})
        for st in msg.states:
            name = id2name.get(st.joint_id, f"joint_{st.joint_id}")
            entity = id2entity.get(st.joint_id, f"eo:joint/ti5/{name}")
            self.push(entity, "joint_angle", float(st.radian))
            if st.status != 0:
                # 阶段三（故障接入）埋点：status≠0 即关节故障/报警
                self.get_logger().warn(
                    f"关节 {name}(id={st.joint_id}) 状态异常 status={st.status}")

    def on_handstate(self, msg: HandState) -> None:
        hand_entity = self.cfg.get("hand_entity", {}).get(
            msg.hand_name, f"eo:part/ti5/{msg.hand_name or 'hand'}")
        # 手部连接状态（0/1）
        self.push(hand_entity, "hand_connected", 1.0 if msg.is_connected else 0.0)
        for f in msg.fingers:
            self.push(f"{hand_entity}/finger{f.finger_id}", "finger_angle", float(f.angle))

    # ---------------------------------------------------------------- 上报
    def push(self, entity: str, metric: str, value: float) -> None:
        with self.lock:
            self.buffer.append({
                "entity_ref": entity, "metric_code": metric, "value": value,
            })

    def flush(self) -> None:
        with self.lock:
            if not self.buffer:
                return
            points = self.buffer
            self.buffer = []
        try:
            self._post(points)
        except Exception as e:  # noqa: BLE001
            self.get_logger().error(f"上报失败：{e}")

    def _post(self, points: List[Dict[str, Any]]) -> None:
        url = self.cfg["ontology_url"].rstrip("/") + "/internal/ontology/telemetry"
        data = json.dumps({"points": points}).encode("utf-8")
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json",
                     "X-Internal-Token": self.cfg.get("token", "test-ontology-token")},
        )
        urllib.request.urlopen(req, timeout=5)


def main() -> None:
    ap = argparse.ArgumentParser(description="ROS2 → 本体引擎遥测桥接")
    ap.add_argument("--config", required=True, help="桥接映射配置 YAML 路径")
    args = ap.parse_args()

    cfg = load_config(args.config)
    rclpy.init()
    node = TelemetryBridge(cfg)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
