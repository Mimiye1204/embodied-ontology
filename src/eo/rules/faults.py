# -*- coding: utf-8 -*-
"""故障传播推理（L2 规则层）。

传播依据 = FaultMode 故障模式库（ADR-1，数据驱动）：
  FaultEvent -of_mode→ FaultMode -affects_capability→ Capability ←-requires_capability- Task
  以及      FaultMode -affects_bodypart→ BodyPart

- 正向（影响面）：事件 → 模式 → 失效能力 → 受影响任务
- 反向（根因定位）：失败任务 → 依赖链回溯 → 可疑部件
- 兜底：事件无模式时按直接关联部件做结构化传播
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from ..graph.base import GraphStore


@dataclass
class FaultImpact:
    faulty_parts: List[str] = field(default_factory=list)
    lost_capabilities: List[str] = field(default_factory=list)
    affected_tasks: List[str] = field(default_factory=list)


def _tasks_of_capabilities(store: GraphStore, cap_ids: List[str]) -> List[str]:
    task_ids = set()
    for cap_id in cap_ids:
        for task in store.in_neighbors(cap_id, "requires_capability"):
            task_ids.add(task.id)
    return sorted(task_ids)


def provide_chain(store: GraphStore, part_id: str) -> List[str]:
    """部件故障时「提供能力」的部件 id 列表。

    - 起始部件本身提供能力（功能部件）→ 直接返回它自己（不向上传播）；
    - 起始部件不提供能力（物理关节）→ 沿 part_of 上溯到第一个提供能力的功能部件。
    """
    if store.out_neighbors(part_id, "provides_capability"):
        return [part_id]
    current = part_id
    seen = set()
    while current and current not in seen:
        seen.add(current)
        parents = store.out_neighbors(current, "part_of")
        if not parents:
            break
        current = parents[0].id
        if store.out_neighbors(current, "provides_capability"):
            return [current]
    return []


def effective_health(store: GraphStore, part_id: str) -> str:
    """功能部件的「有效健康」：自己 + 子关节（part_of 反向）中最差状态。

    功能部件 health=ok 但某子关节 health=fault → 有效健康 fault（故障沿树传播）。
    """
    node = store.get_node(part_id)
    if node is None:
        return "ok"
    health = node.get("health", "ok")
    for child in store.in_neighbors(part_id, "part_of"):
        ch = child.get("health", "ok")
        if ch == "fault":
            return "fault"
        if ch == "degraded" and health != "fault":
            health = "degraded"
    return health


def propagate_fault_event(store: GraphStore, event_id: str) -> FaultImpact:
    """正向传播：故障事件（优先走模式库）→ 影响面。"""
    impact = FaultImpact()

    modes = store.out_neighbors(event_id, "of_mode")
    if modes:
        mode = modes[0]
        impact.faulty_parts = sorted(p.id for p in store.out_neighbors(mode.id, "affects_bodypart"))
        impact.lost_capabilities = sorted(
            c.id for c in store.out_neighbors(mode.id, "affects_capability"))

    # 模式库无静态 affects_bodypart 时（如关节故障模式，动态指定关节），
    # 回退到事件直接关联部件，并沿 part_of 上溯到功能部件推导能力失效。
    if not impact.faulty_parts:
        for part in store.out_neighbors(event_id, "affects_bodypart"):
            impact.faulty_parts.append(part.id)
            for provider in provide_chain(store, part.id):
                for c in store.out_neighbors(provider, "provides_capability"):
                    impact.lost_capabilities.append(c.id)

    impact.faulty_parts = sorted(set(impact.faulty_parts))
    impact.lost_capabilities = sorted(set(impact.lost_capabilities))
    impact.affected_tasks = _tasks_of_capabilities(store, impact.lost_capabilities)
    return impact


def propagate_fault(store: GraphStore, bodypart_id: str) -> FaultImpact:
    """正向传播：直接给故障部件（不经过模式库）。

    支持关节级故障：关节不直接提供能力时，沿 part_of 上溯到功能部件再推导。
    """
    impact = FaultImpact(faulty_parts=[bodypart_id])
    caps = set()
    for provider in provide_chain(store, bodypart_id):
        for c in store.out_neighbors(provider, "provides_capability"):
            caps.add(c.id)
    impact.lost_capabilities = sorted(caps)
    impact.affected_tasks = _tasks_of_capabilities(store, impact.lost_capabilities)
    return impact


def root_cause(store: GraphStore, task_id: str) -> List[str]:
    """反向根因定位：失败任务依赖链上 health ∈ {fault, degraded} 的部件/关节。"""
    suspects: List[str] = []
    for cap in store.out_neighbors(task_id, "requires_capability"):
        for part in store.in_neighbors(cap.id, "provides_capability"):
            if part.get("health", "ok") in ("fault", "degraded"):
                suspects.append(part.id)
            # 子关节（part_of 反向）健康也参与根因
            for child in store.in_neighbors(part.id, "part_of"):
                if child.get("health", "ok") in ("fault", "degraded"):
                    suspects.append(child.id)
    return sorted(set(suspects))
