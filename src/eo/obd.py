# -*- coding: utf-8 -*-
"""OBD 诊断服务（预留模块）：车载/设备诊断系统可调用本体完成故障链路推理。

OBD 适配器（读 CAN 总线 / OBD-II）拿到 DTC 后调用本服务：
  - report(dtc)：上报一个 DTC → 注入故障 → 全量故障链路推理
  - clear(dtc) ：清除故障（部件恢复健康）
  - diagnose() ：当前累积故障状态的全量推理（多 DTC 合并影响）

故障链路推理 = 正向（故障 → 能力失效 → 受影响任务，冗余感知）+ 反向（根因溯源）
+ 安全约束判断（critical 阻断 / warning 降级）。

有状态设计：多个 DTC 可同时活跃，推理考虑合并故障；清除后重新推理。
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .graph import MemoryStore
from .graph.loader import load_entities
from .reasoning import trace_root_cause
from .rules import DOMAIN_RULES, FAULT_RULES
from .rules.framework import RuleEngine


@dataclass
class FaultChainReport:
    active_dtcs: List[str] = field(default_factory=list)          # 活跃 DTC 码
    active_modes: List[str] = field(default_factory=list)         # 对应故障模式
    faulted_parts: List[str] = field(default_factory=list)        # 故障部件
    lost_capabilities: List[str] = field(default_factory=list)    # 失效能力（冗余感知）
    affected_tasks: List[str] = field(default_factory=list)       # 受影响任务（级联）
    root_causes: List[str] = field(default_factory=list)          # 根因实体（受影响任务溯源汇总）
    critical: bool = False                                        # 是否存在严重故障
    blocked_tasks: List[str] = field(default_factory=list)        # 安全阻断的任务
    reasons: List[str] = field(default_factory=list)              # 安全判断说明


class OBDService:
    """OBD 故障链路推理服务（预留：接真实 OBD 数据源时按此接口调用）。"""

    def __init__(self, entities: List[Dict[str, Any]]) -> None:
        self.entities = entities
        self._active: Dict[str, str] = {}   # dtc_code -> mode_id
        self._store = MemoryStore()

    # ---------------------------------------------------------------- 状态
    def _mode_of(self, dtc: str) -> Optional[Dict[str, Any]]:
        return next((e for e in self.entities
                     if e["type"] == "FaultMode" and e.get("dtc_code") == dtc), None)

    def _rebuild(self) -> MemoryStore:
        """按当前活跃 DTC 重建世界（干净副本 + 注入合并故障）。"""
        faulted = set()
        for mode_id in self._active.values():
            mode = next(e for e in self.entities if e["id"] == mode_id)
            faulted.update(mode.get("affects_bodypart", []))

        ents = copy.deepcopy(self.entities)
        for e in ents:
            if e["type"] == "BodyPart":
                e["health"] = "fault" if e["id"] in faulted else "ok"
            elif e["type"] == "FaultEvent":
                e["status"] = "resolved"
        store = MemoryStore()
        load_entities(store, ents)
        return store

    # ---------------------------------------------------------------- 推理
    def _diagnose(self) -> FaultChainReport:
        self._store = self._rebuild()
        eng = RuleEngine(self._store)
        eng.add_rules(DOMAIN_RULES + FAULT_RULES)
        eng.run()

        lost = sorted(f.s for f in eng.facts.values() if f.p == "lost")
        affected = sorted(f.s for f in eng.facts.values() if f.p == "affected_by_fault")

        root_causes: set = set()
        for task_id in affected:
            for c in trace_root_cause(self._store, task_id).causes:
                root_causes.add(c.entity)

        critical = any(
            next(e for e in self.entities if e["id"] == mid).get("default_severity") == "critical"
            for mid in self._active.values())

        reasons = [f"严重故障 → 阻断 {len(affected)} 个任务执行"] if critical \
            else [f"告警级故障 → {len(affected)} 个任务受影响，建议降级运行"] if affected \
            else ["无活跃故障"]

        return FaultChainReport(
            active_dtcs=sorted(self._active),
            active_modes=sorted(self._active.values()),
            faulted_parts=sorted({p for mid in self._active.values()
                                  for p in next(e for e in self.entities
                                                if e["id"] == mid).get("affects_bodypart", [])}),
            lost_capabilities=lost,
            affected_tasks=affected,
            root_causes=sorted(root_causes),
            critical=critical,
            blocked_tasks=affected if critical else [],
            reasons=reasons,
        )

    # ---------------------------------------------------------------- 对外接口
    def report(self, dtc: str) -> Optional[FaultChainReport]:
        """上报一个 DTC；未知码返回 None。"""
        mode = self._mode_of(dtc)
        if mode is None:
            return None
        self._active[dtc] = mode["id"]
        return self._diagnose()

    def clear(self, dtc: str) -> bool:
        """清除一个 DTC（恢复其部件健康）；不存在返回 False。"""
        if dtc in self._active:
            del self._active[dtc]
            self._diagnose()
            return True
        return False

    def diagnose(self) -> FaultChainReport:
        """当前累积故障状态的全量推理。"""
        return self._diagnose()

    def active_dtcs(self) -> List[str]:
        return sorted(self._active)


def report_text(r: FaultChainReport) -> str:
    """人类可读的故障链路报告。"""
    lines = [
        f"活跃 DTC：{r.active_dtcs or '（无）'}",
        f"故障部件：{r.faulted_parts or '（无）'}",
        f"失效能力：{r.lost_capabilities or '（无）'}",
        f"受影响任务：{r.affected_tasks or '（无）'}",
        f"根因：{r.root_causes or '（无）'}",
        "安全约束判断：",
    ]
    for reason in r.reasons:
        lines.append(f"  {'⛔' if r.critical else '⚠' if r.affected_tasks else '✓'} {reason}")
    if r.blocked_tasks:
        lines.append(f"  阻断任务：{r.blocked_tasks}")
    return "\n".join(lines)
