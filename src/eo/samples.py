# -*- coding: utf-8 -*-
"""扩充 Demo 样例演示：故障链路 / 时序 / Action 用例 三个维度。

对应 examples/ 下三个独立样例文件（均不破坏 fleet.json / faults.json）：
  fault_chain.json      故障链路（冗余级联 + 多级级联 + 降级）
  telemetry_samples.json  时序样本序列（演示 last/avg/min/max/rate 聚合）
  action_cases.json       Action 拦截用例（补齐 gripper 维度，五种拦截全覆盖）
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import List


@dataclass
class SampleSection:
    title: str
    lines: List[str] = field(default_factory=list)


def _load(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _iso(s: str) -> datetime:
    return datetime.fromisoformat(s)


# ================================================================ 故障链路
def _fault_chain(fleet, chain) -> SampleSection:
    from .crud import OntologyCRUD
    from .obd import OBDService
    from .rules import check_reachability

    merged = fleet + chain
    lines: List[str] = []

    # 合并样例过 Gate A（证明新样例引用完整、合法）
    OntologyCRUD().load(merged)
    lines.append(f"合并样例 {len(merged)} 实体（fleet 51 + 故障链路 6）过 Gate A ✓")

    # 冗余级联：push 由 arm + base 双提供
    svc = OBDService(merged)
    r1 = svc.report("C1021")
    lines.append("冗余级联 · 仅手臂失效 C1021：")
    lines.append(f"  失效能力 {r1.lost_capabilities} → 受影响任务 {r1.affected_tasks}")
    lines.append("  push 由 arm+base 双提供，arm 故障但 base 健康 → push 仍可用（冗余兜底）")

    r2 = svc.report("C1022")
    lines.append("冗余级联 · 底盘也失效 C1022（双提供者全故障）：")
    lines.append(f"  失效能力 {r2.lost_capabilities} → 受影响任务 {r2.affected_tasks}")
    lines.append("  push 此刻才失效 → push-box 中断（级联）")

    # 降级：漂移 → six-axis-force degraded（非 fault）
    crud = OntologyCRUD()
    crud.load(merged)
    crud.store.get_node("eo:part/ti5/six-axis-force").properties["health"] = "degraded"
    d = check_reachability(crud.store, "eo:task/grasp-egg")
    lines.append(f"降级 · 传感器漂移（six-axis-force health=degraded）：grasp-egg → "
                 f"verdict={d.verdict}（降级但可用，非 infeasible）")

    return SampleSection("[故障链路] 冗余级联 · 多级级联 · 降级", lines)


# ================================================================ 时序
def _telemetry(samples, fleet) -> SampleSection:
    from .crud import OntologyCRUD
    from .timeseries import SqliteTelemetryStore
    from .timeseries.binding import BindingRegistry

    ts = SqliteTelemetryStore(":memory:")
    for s in samples:
        ts.insert(s["entity_ref"], s["metric"], float(s["value"]), s["time"])

    force = [s for s in samples if s["metric"] == "force_reading"]
    joint = [s for s in samples if s["metric"] == "joint_angle"]
    battery = [s for s in samples if s["metric"] == "battery"]

    lines: List[str] = []
    fvals = [f["value"] for f in force]
    lines.append(f"force_reading（{len(fvals)} 点衰减剖面 12.28→0.50）："
                 f"last={fvals[-1]} · min={min(fvals)} · max={max(fvals)} · "
                 f"avg={round(sum(fvals) / len(fvals), 2)}")

    t0, t1 = _iso(joint[0]["time"]), _iso(joint[-1]["time"])
    dt = (t1 - t0).total_seconds()
    dval = joint[-1]["value"] - joint[0]["value"]
    lines.append(f"joint_angle（{len(joint)} 点 0→50°）："
                 f"rate=Δ{round(dval, 1)}°/Δ{dt:.0f}s = {round(dval / dt, 2)}°/s")

    bvals = [b["value"] for b in battery]
    lines.append(f"battery（{len(bvals)} 点）：last={bvals[-1]}（从 {bvals[0]} 递减）")

    # 现有绑定物化（last 聚合）
    crud = OntologyCRUD()
    crud.load(fleet)
    bindings = BindingRegistry(crud.store, ts)
    cur = bindings.read("eo:part/ti5/six-axis-force", "current_force")
    lines.append(f"绑定物化（last）：force_reading → current_force = {cur} N")

    return SampleSection("[时序] 样本序列 · 五种聚合算子", lines)


# ================================================================ Action 用例
def _actions(fleet, action_cases) -> SampleSection:
    from .crud import OntologyCRUD
    from .rules import intercept_report

    crud = OntologyCRUD()
    crud.load(fleet + action_cases)
    lines: List[str] = []

    cases = [
        ("eo:task/lift-dumbbell", "新增重物哑铃 5kg（补齐 gripper 维度）"),
        ("eo:task/carry-slip-cup", "湿滑表面（surface）"),
        ("eo:task/sit-down", "位形限制（pose）"),
        ("eo:task/push-box", "超重箱子（load + torque）"),
        ("eo:task/carry-kettle", "力矩超限（torque）"),
    ]
    for task_id, note in cases:
        r = intercept_report(crud.store, task_id)
        if r.allowed:
            lines.append(f"{task_id}（{note}）：✓ 放行")
        else:
            kinds = " + ".join(h.kind for h in r.interceptions)
            lines.append(f"{task_id}（{note}）：⛔ 拦截 [{kinds}]")
            for h in r.interceptions:
                lines.append(f"    ↳ {h.reason}")

    return SampleSection("[Action 用例] 五种拦截维度全覆盖", lines)


# ================================================================ 入口
def run_samples(data_dir: str) -> List[SampleSection]:
    fleet = _load(os.path.join(data_dir, "fleet.json"))
    chain = _load(os.path.join(data_dir, "fault_chain.json"))
    action_cases = _load(os.path.join(data_dir, "action_cases.json"))
    samples = _load(os.path.join(data_dir, "telemetry_samples.json"))
    return [_fault_chain(fleet, chain), _telemetry(samples, fleet), _actions(fleet, action_cases)]


def samples_text(sections: List[SampleSection]) -> str:
    out = ["=" * 72,
           "具身本体论引擎 · 扩充 Demo 样例演示",
           "故障链路（冗余级联/多级级联/降级）· 时序（五种聚合）· Action 用例（五种拦截）",
           "=" * 72]
    for s in sections:
        out.append("")
        out.append(s.title)
        out.extend(f"    {l}" for l in s.lines)
    return "\n".join(out)
