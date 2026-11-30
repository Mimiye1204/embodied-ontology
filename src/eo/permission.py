# -*- coding: utf-8 -*-
"""任务执行权限判断：依据 Link（可达性依赖链）+ Action（拦截/下发权限）。

三层判断合成一个「执行权限」结论：
  ① Link 可达性  —— requires_capability→provides_capability→部件健康 + 指派范围
                    （能不能做）
  ② Action 拦截  —— 约束库驱动（力矩/负载/抓握/位形/表面）（会不会被拦）
  ③ Action 下发权限 —— dispatch 动作已注册 + 任务非终态（允不允许下发）

allowed = 可达 且 无拦截 且 可下发。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from .graph.base import GraphStore
from .rules import check_reachability, intercept_action


@dataclass
class ExecutionPermission:
    task_id: str
    verdict: str                    # feasible / constrained / infeasible
    reachable: bool                 # Link 可达性
    interceptions: List[str] = field(default_factory=list)  # Action 拦截维度
    dispatchable: bool = True       # Action 下发权限（动作注册 + 非终态）
    allowed: bool = False           # 最终执行权限
    reasons: List[str] = field(default_factory=list)


def check_execution_permission(store: GraphStore, task_id: str,
                               registry: Optional[Any] = None) -> ExecutionPermission:
    """判断任务是否允许执行（Link 可达性 + Action 拦截/下发权限）。"""
    r = check_reachability(store, task_id)
    hits = intercept_action(store, task_id)
    task = store.get_node(task_id)

    reachable = (r.verdict == "feasible")

    # ③ Action 下发权限：dispatch 动作已注册 + 任务非终态
    dispatchable = True
    if registry is not None:
        dispatchable = "task.dispatch" in registry.actions
    if task is not None and task.get("status") in ("succeeded", "failed", "canceled"):
        dispatchable = False

    reasons: List[str] = []
    if not reachable:
        reasons.extend(r.problems)
    for h in hits:
        reasons.append(f"[{h.kind}] {h.reason}")
    if not dispatchable:
        reasons.append(f"任务状态 {task.get('status') if task else '?'} 不可下发")

    allowed = reachable and not hits and dispatchable

    return ExecutionPermission(
        task_id=task_id,
        verdict=r.verdict,
        reachable=reachable,
        interceptions=[h.kind for h in hits],
        dispatchable=dispatchable,
        allowed=allowed,
        reasons=reasons,
    )


def permission_text(p: ExecutionPermission) -> str:
    icon = "✓ 允许执行" if p.allowed else "⛔ 禁止执行"
    lines = [f"{icon}  {p.task_id}（verdict={p.verdict}）"]
    lines.append(f"  ① Link 可达性：{'可达' if p.reachable else '不可达'}")
    lines.append(f"  ② Action 拦截：{p.interceptions or '无'}")
    lines.append(f"  ③ Action 下发权限：{'可下发' if p.dispatchable else '不可下发'}")
    for reason in p.reasons:
        lines.append(f"     ↳ {reason}")
    return "\n".join(lines)
