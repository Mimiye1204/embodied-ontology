# -*- coding: utf-8 -*-
"""图查询缓存（知识库优化）：按图版本号失效，图未变则复用上次结果。

机制：
  - 每个 GraphStore 带 version（变更计数，add_node/add_edge/clear 递增）
  - 缓存键 = (store 身份, store.version, 查询键)；版本变了缓存自动失效
  - 读多写少的查询（可达性/根因/依赖闭包/能力视图）受益最大

用法：
  from eo.query_cache import cached_reachability, cached_trace_root_cause
  r = cached_reachability(store, "eo:task/grasp-egg")   # 首次算，之后命中缓存
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Hashable, Tuple

from .graph.base import GraphStore
from .reasoning import dependency_closure, trace_root_cause
from .rules import check_reachability


class QueryCache:
    def __init__(self) -> None:
        # id(store) -> (version, {key: result})
        self._by_store: Dict[int, Tuple[int, Dict[Hashable, Any]]] = {}

    def cached(self, store: GraphStore, key: Hashable, compute: Callable[[], Any]) -> Any:
        sid = id(store)
        version = getattr(store, "version", 0)
        entry = self._by_store.get(sid)
        if entry is not None and entry[0] == version and key in entry[1]:
            return entry[1][key]
        result = compute()
        if entry is not None and entry[0] == version:
            entry[1][key] = result          # 同版本累加
        else:
            self._by_store[sid] = (version, {key: result})   # 版本变了，重建
        return result

    def clear(self) -> None:
        self._by_store.clear()

    @property
    def size(self) -> int:
        return sum(len(entry[1]) for entry in self._by_store.values())


# 全局缓存实例
QUERY_CACHE = QueryCache()


# ---------------------------------------------------------------- 缓存包装
def cached_reachability(store: GraphStore, task_id: str):
    """任务可达性（缓存：图未变则复用上次结论）。"""
    return QUERY_CACHE.cached(store, ("reachability", task_id),
                              lambda: check_reachability(store, task_id))


def cached_trace_root_cause(store: GraphStore, symptom_id: str):
    """根因溯源（缓存）。"""
    return QUERY_CACHE.cached(store, ("root_cause", symptom_id),
                              lambda: trace_root_cause(store, symptom_id))


def cached_dependency_closure(store: GraphStore, task_id: str):
    """依赖闭包（缓存）。"""
    return QUERY_CACHE.cached(store, ("deps", task_id),
                              lambda: dependency_closure(store, task_id))
