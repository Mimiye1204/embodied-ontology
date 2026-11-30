# -*- coding: utf-8 -*-
"""能力字典视图 + 平台字段对齐校验（输出给存量调度中台）。

- build_capability_dictionary：完善的能力字典 —— 机器人身份 + 部件(硬件规格) + 能力
  + 约束 + 活跃故障 + 测点注册表，一份字典看清「这台机器人是什么、能干什么」。
- validate_field_alignment：本体字段 vs 平台 Robot 模型字段的对齐校验，
  分四类：直接对齐 / 动态对齐 / 本体独有 / 平台独有。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .graph.base import GraphStore
from .views import build_capability_view


# ---- 平台 Robot 模型字段清单（robot-dispatch-server/internal/model/national.go 摘录）----
PLATFORM_ROBOT_FIELDS = {
    "id", "name", "model", "form", "scene", "project_id", "city", "status",
    "battery", "task", "area", "source", "temp", "voltage", "robot_state",
    "battery_threshold", "signal", "charging", "wifi_ssid", "app_version", "sn",
    "device_mac", "map_name", "located", "pos_x", "pos_y", "pos_theta", "last_sync_at",
    "owner", "asset_code", "enabled", "mode", "speed_limit", "cur_speed", "odometer",
    "today_km", "today_min", "estop", "takeover_by", "ip", "link", "fw", "remark",
    "last_cmd_at", "ti5", "gateway_url",
}

# ---- 本体字段 → 平台字段（直接对齐）----
DIRECT_ALIGN = {
    "label": "name",
    "serial": "sn",
    "model": "model",
    "status": "status",
    "firmware_version": "fw",
    "id": "id",
}

# ---- 本体动态属性 → 平台字段（经时序绑定物化）----
DYNAMIC_ALIGN = {
    "current_battery": "battery",
}

# ---- 本体独有（平台无对应字段，需平台扩展）----
ONTOLOGY_ONLY = [
    "has_part（部件树）", "capabilities（能力清单）", "constraints（约束）",
    "parts（部件硬件规格：dof/力矩/抓握力）", "health（部件健康）", "located_at（所在场地）",
]


# ---------------------------------------------------------------- 能力字典
def build_capability_dictionary(store: GraphStore,
                                robot_id: Optional[str] = None) -> Dict[str, Any]:
    """完善的能力字典：身份 + 部件硬件规格 + 能力 + 约束 + 故障 + 测点。"""
    view = build_capability_view(store, robot_id=robot_id)

    robots = []
    for r in view["robots"]:
        # 部件硬件规格（dof / 力矩上限 / 抓握力 / 负载）
        parts = []
        for p in store.nodes():
            if p.type != "BodyPart":
                continue
            from .rules.reachability import part_of_robot
            if not part_of_robot(store, p.id, r["id"]):
                continue
            parts.append({
                "id": p.id,
                "label": p.get("label", ""),
                "dof": p.get("dof"),
                "torque_limit_nm": p.get("torque_limit_nm"),
                "grip_force_n": p.get("grip_force_n"),
                "load_capacity_kg": p.get("load_capacity_kg"),
                "health": p.get("health", "ok"),
            })
        robots.append({
            "identity": {
                "id": r["id"], "serial": r["serial"], "model": r["model"],
                "status": r["status"], "name": store.get_node(r["id"]).get("label", ""),
                "firmware_version": store.get_node(r["id"]).get("firmware_version"),
            },
            "parts": sorted(parts, key=lambda x: x["id"]),
            "capabilities": r["capabilities"],
            "constraints": r["constraints"],
            "active_faults": r["active_faults"],
        })

    return {
        "id": view["id"],
        "generated_at": view["generated_at"],
        "view_schema_version": view["view_schema_version"],
        "ontology_version": view["ontology_version"],
        "robots": robots,
        "metrics": view["metrics"],
    }


# ---------------------------------------------------------------- 字段对齐校验
@dataclass
class AlignmentReport:
    direct: List[Dict[str, str]] = field(default_factory=list)     # 本体→平台 直接对齐
    dynamic: List[Dict[str, str]] = field(default_factory=list)    # 本体动态属性→平台
    ontology_only: List[str] = field(default_factory=list)         # 本体独有
    platform_only: List[str] = field(default_factory=list)         # 平台独有


def validate_field_alignment() -> AlignmentReport:
    """本体字段 vs 平台 Robot 模型字段的对齐校验。"""
    report = AlignmentReport()
    report.direct = [{"ontology": k, "platform": v} for k, v in DIRECT_ALIGN.items()]
    report.dynamic = [{"ontology": k, "platform": v} for k, v in DYNAMIC_ALIGN.items()]
    report.ontology_only = sorted(ONTOLOGY_ONLY)

    platform_covered = set(DIRECT_ALIGN.values()) | set(DYNAMIC_ALIGN.values()) | {"ti5"}
    report.platform_only = sorted(PLATFORM_ROBOT_FIELDS - platform_covered)
    return report


def alignment_report_text(r: AlignmentReport) -> str:
    lines = [
        "本体 ↔ 平台 Robot 模型字段对齐校验",
        "",
        f"✅ 直接对齐（{len(r.direct)}）：",
    ]
    for m in r.direct:
        lines.append(f"   {m['ontology']} → {m['platform']}")
    lines += [f"🔀 动态对齐（{len(r.dynamic)}，经时序绑定物化）："]
    for m in r.dynamic:
        lines.append(f"   {m['ontology']} → {m['platform']}")
    lines += [f"⚠️ 本体独有（{len(r.ontology_only)}，平台需扩展字段/表）："]
    for f in r.ontology_only:
        lines.append(f"   {f}")
    lines += [f"⬜ 平台独有（{len(r.platform_only)}，本体不覆盖，平台侧业务字段）："]
    for f in r.platform_only:
        lines.append(f"   {f}")
    return "\n".join(lines)
