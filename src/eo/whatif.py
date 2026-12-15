# -*- coding: utf-8 -*-
"""What-if 反事实推演（通用化）。

与 obd._rebuild 的区别：obd 只做故障域（DTC 注入），本模块通用化——
可对任意实体的任意属性做「假设变更」（部件健康、物体重量、任务指派、表面状态…），
重跑推理，对比可达性/能力健康/根因的变化。基于当前世界只读推演，不落库、不改原世界。

用法：
  from eo.whatif import WhatIfEngine
  wi = WhatIfEngine(crud)
  r = wi.counterfactual([
      {"id": "eo:part/ti5/arm", "health": "fault"},
      {"id": "eo:object/cup", "weight_kg": 5.0},
  ])
  # r.to_dict() → 可 JSON 序列化，供 REST/前端消费
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .graph import MemoryStore
from .graph.loader import load_entities
from .reasoning import trace_root_cause
from .rules import check_reachability, effective_health

# verdict 顺序（用于排序比较严重性）
_VERDICT_ORDER = {"feasible": 0, "constrained": 1, "infeasible": 2, "rewrite": 3}


@dataclass
class WhatIfResult:
    """反事实推演结果：假设世界 vs 当前世界的对比。"""
    changes: List[Dict[str, Any]] = field(default_factory=list)          # 假设变更
    task_verdict_changes: List[Dict[str, str]] = field(default_factory=list)  # 任务可达性变化
    capability_changes: List[Dict[str, str]] = field(default_factory=list)    # 能力健康变化
    lost_capabilities: List[str] = field(default_factory=list)           # 失效能力
    root_causes: Dict[str, List[str]] = field(default_factory=dict)      # 受影响任务的根因
    summary: List[str] = field(default_factory=list)                     # 人类可读总结

    def to_dict(self) -> Dict[str, Any]:
        return {
            "changes": self.changes,
            "task_verdict_changes": self.task_verdict_changes,
            "capability_changes": self.capability_changes,
            "lost_capabilities": self.lost_capabilities,
            "root_causes": self.root_causes,
            "summary": self.summary,
        }


def _capability_health(store, cap_id: str) -> str:
    """能力的有效健康：提供部件有效健康中最优者（ok > degraded > fault > none）。"""
    providers = store.in_neighbors(cap_id, "provides_capability")
    healths = [effective_health(store, p.id) for p in providers]
    if "ok" in healths:
        return "ok"
    if "degraded" in healths:
        return "degraded"
    if "fault" in healths:
        return "fault"
    return "none"


class WhatIfEngine:
    """反事实推演引擎（只读，不修改传入的 crud）。"""

    def __init__(self, crud) -> None:
        self.crud = crud

    # ---------------------------------------------------------------- 计算
    def _compute(self, entities: List[Dict[str, Any]]) -> Dict[str, Any]:
        """重建内存世界 → 计算任务 verdict + 能力健康。"""
        store = MemoryStore()
        load_entities(store, entities)
        verdicts = {n.id: check_reachability(store, n.id).verdict
                    for n in store.nodes() if n.type == "Task"}
        cap_health = {n.id: _capability_health(store, n.id)
                      for n in store.nodes() if n.type == "Capability"}
        return {"store": store, "verdicts": verdicts, "cap_health": cap_health}

    # ---------------------------------------------------------------- 推演
    def counterfactual(self, changes: List[Dict[str, Any]]) -> WhatIfResult:
        """应用假设变更，重推，对比当前世界。返回 WhatIfResult。"""
        result = WhatIfResult(changes=changes)

        # 1. 基线（当前世界）
        base_entities = [copy.deepcopy(e) for e in self.crud.entities.values()]
        base = self._compute(base_entities)

        # 2. 假设世界（应用变更，绕过 Gate A——反事实允许「假设违反约束」）
        entities = copy.deepcopy(base_entities)
        by_id = {e["id"]: e for e in entities}
        for c in changes:
            eid = c.get("id")
            if eid not in by_id:
                continue
            for slot, value in c.items():
                if slot != "id":
                    by_id[eid][slot] = value
        hypo = self._compute(entities)
        hypo_store = hypo["store"]

        # 3. 任务可达性对比
        for tid, base_v in base["verdicts"].items():
            new_v = hypo["verdicts"].get(tid)
            if new_v != base_v:
                result.task_verdict_changes.append({
                    "task_id": tid, "from": base_v, "to": new_v,
                })

        # 4. 能力健康对比 + 失效能力
        for cid, base_h in base["cap_health"].items():
            new_h = hypo["cap_health"].get(cid)
            if new_h != base_h:
                result.capability_changes.append({
                    "capability_id": cid, "from": base_h, "to": new_h,
                })
                if new_h in ("fault", "none"):
                    result.lost_capabilities.append(cid)

        # 5. 受影响任务的根因
        for ch in result.task_verdict_changes:
            if _VERDICT_ORDER.get(ch["to"], 0) >= _VERDICT_ORDER["infeasible"]:
                rc = trace_root_cause(hypo_store, ch["task_id"])
                result.root_causes[ch["task_id"]] = [c.entity for c in rc.causes]

        result.summary = self._summarize(result)
        return result

    # ---------------------------------------------------------------- 总结
    def _summarize(self, r: WhatIfResult) -> List[str]:
        lines = [f"假设变更 {len(r.changes)} 项"]
        for c in r.changes:
            patch = {k: v for k, v in c.items() if k != "id"}
            lines.append(f"  · {c.get('id')} → {patch}")
        if r.task_verdict_changes:
            lines.append(f"任务可达性变化 {len(r.task_verdict_changes)} 项：")
            for ch in r.task_verdict_changes:
                arrow = "↓" if _VERDICT_ORDER.get(ch["to"], 0) > _VERDICT_ORDER.get(ch["from"], 0) else "↑"
                lines.append(f"  {arrow} {ch['task_id']}: {ch['from']} → {ch['to']}")
        else:
            lines.append("任务可达性：无变化")
        if r.lost_capabilities:
            lines.append(f"失效能力：{', '.join(r.lost_capabilities)}")
        return lines
