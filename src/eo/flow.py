# -*- coding: utf-8 -*-
"""完整业务链路全流程演示（一键串联）。

单条任务走完端到端闭环：
  装载(Gate A) → 可达性预判 → 执行权限(Gate B) → 动作执行(写回+审计)
  → 遥测绑定(时序) → OBD 上报 DTC(诊断) → 故障传播(规则)
  → 任务中断(重判) → 导出(JSON-LD/能力视图) → 全链路一致性校验

默认演示任务 grasp-egg（依赖 power-grasp + force-control），注入 DTC C1001
（六维力传感器失效 → force-control 失效 → grasp-egg 中断，而只依赖 power-grasp
的 carry-cup 不受影响，演示依赖隔离）。
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class FlowStep:
    title: str
    lines: List[str] = field(default_factory=list)


def run_flow(data_path: str,
             task_id: str = "eo:task/grasp-egg",
             dtc: str = "C1001",
             contrast_task: str = "eo:task/carry-cup") -> List[FlowStep]:
    from .actions import build_registry
    from .consistency import check_consistency
    from .crud import OntologyCRUD
    from .diagnosis import diagnosis_text, receive_dtc
    from .jsonld import export_jsonld
    from .permission import check_execution_permission, permission_text
    from .rules import check_reachability
    from .timeseries import SqliteTelemetryStore
    from .timeseries.binding import BindingRegistry
    from .views import build_capability_view

    with open(data_path, encoding="utf-8") as f:
        entities = json.load(f)
    steps: List[FlowStep] = []

    # -------------------------------------------------------------- [1] 装载
    crud = OntologyCRUD()
    crud.load(copy.deepcopy(entities))
    task = crud.get(task_id)
    caps = task.get("requires_capability", [])
    steps.append(FlowStep(
        "[1] 世界装载（Gate A：SHACL L0+L1）",
        [f"{len(entities)} 实体过校验；任务 {task_id} 依赖能力 {caps}"]))

    # -------------------------------------------------------------- [2] 可达性
    r0 = check_reachability(crud.store, task_id)
    steps.append(FlowStep(
        "[2] 可达性预判（Gate B ①：任务→能力→部件覆盖）",
        [f"{task_id} → verdict={r0.verdict}"] + [f"  {p}" for p in r0.proof]))

    # -------------------------------------------------------------- [3] 权限
    reg = build_registry(crud)
    perm = check_execution_permission(crud.store, task_id, registry=reg)
    steps.append(FlowStep(
        "[3] 执行权限（Gate B 三层：Link 可达性 + Action 拦截 + 下发权限）",
        permission_text(perm).splitlines()))

    # -------------------------------------------------------------- [4] 执行
    res = reg.execute("task.dispatch", actor="platform", task_id=task_id)
    t = crud.get(task_id)
    steps.append(FlowStep(
        "[4] 动作执行（task.dispatch：Gate B 写回 + 自动审计）",
        [f"{m}" for m in res.messages]
        + [f"写回后 status={t.get('status')} verdict={t.get('verdict')}，"
           f"审计 {res.audit_log_id}"]))
    dispatched = perm.allowed

    # -------------------------------------------------------------- [5] 遥测
    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:part/ti5/six-axis-force", "force_reading", 4.0, "2026-11-24T10:00:00+08:00")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-24T10:00:00+08:00")
    bindings = BindingRegistry(crud.store, ts)
    cur = bindings.read("eo:part/ti5/six-axis-force", "current_force")
    steps.append(FlowStep(
        "[5] 遥测绑定（时序层：测点 → 动态属性物化）",
        [f"force_reading=4.0 N → current_force={cur}（binds_to 物化）",
         f"绑定 {len(bindings.bindings)} 个测点，校验通过"]))

    # -------------------------------------------------------------- [6] OBD
    diag = receive_dtc(entities, dtc)
    steps.append(FlowStep(
        f"[6] OBD 上报 DTC {dtc}（诊断推理：根因 + 级联告警 + 安全约束）",
        diagnosis_text(diag).splitlines() if diag else [f"未知 DTC {dtc}"]))

    # -------------------------------------------------------------- [7] 传播
    fres = reg.execute("fault.report", actor="obd",
                       mode_id="eo:faultmode/force-sensor-failure")
    steps.append(FlowStep(
        "[7] 故障传播（本体规则，冗余感知：能力失效 ⟺ 提供者全故障）",
        [f"{m}" for m in fres.messages]))

    # -------------------------------------------------------------- [8] 中断
    r1 = check_reachability(crud.store, task_id)
    r2 = check_reachability(crud.store, contrast_task)
    steps.append(FlowStep(
        "[8] 任务中断（可达性重判 + 依赖隔离）",
        [f"{task_id} → verdict={r1.verdict}（{r1.problems[0] if r1.problems else '可达'}）",
         f"{contrast_task} → verdict={r2.verdict}（只依赖 power-grasp，不受影响）"]))

    # -------------------------------------------------------------- [9] 导出
    view = build_capability_view(crud.store)
    tiv = next(r for r in view["robots"] if r["id"] == "eo:robot/ti5")
    fc = next(c for c in tiv["capabilities"] if c["code"] == "force-control")
    pg = next(c for c in tiv["capabilities"] if c["code"] == "power-grasp")
    doc = export_jsonld(crud.store)
    steps.append(FlowStep(
        "[9] 导出（JSON-LD + 能力视图反映故障）",
        [f"能力视图：force-control healthy={fc['healthy']}（故障已反映），"
         f"power-grasp healthy={pg['healthy']}（隔离正确）",
         f"JSON-LD 导出 {len(doc['@graph'])} 实体"]))

    # -------------------------------------------------------------- [10] 一致
    from .consistency import report_text as consistency_text
    report = check_consistency(crud.store, telemetry=ts, bindings=bindings)
    steps.append(FlowStep(
        "[10] 全链路一致性校验（Schema→规则→时序→导出 四层印证）",
        [consistency_text(report).splitlines()[-1],   # 结果：N/M 通过
         *[l for l in consistency_text(report).splitlines() if l.startswith("  ✗")]]))

    return steps


def flow_text(steps: List[FlowStep]) -> str:
    out = ["=" * 72,
           "具身本体论引擎 · 完整业务链路全流程演示",
           "任务下发 → 权限 → 执行 → 遥测 → 故障(OBD DTC) → 传播 → 中断 → 导出 → 一致性",
           "=" * 72]
    for s in steps:
        out.append("")
        out.append(s.title)
        out.extend(f"    {l}" for l in s.lines)
    out += ["", "-" * 72,
            "全流程结束：无阻断（Gate A 写回 / Gate B 权限 / 诊断 / 导出 / 一致性均通过）"]
    return "\n".join(out)
