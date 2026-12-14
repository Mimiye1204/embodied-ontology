# -*- coding: utf-8 -*-
"""生成离线兜底数据 demo-fallback-data.js。

大会演示的「永不翻车」兜底：当后端（Docker 三件套）不可用时，
demo-console.html 回退到本文件里的预计算快照，回放完整剧本（normal→fault→恢复）。

本脚本从本体引擎（MemoryStore + 真实 fleet.json）预计算：
  - graph（normal / fault 两份：节点 + 边）
  - tasks（normal / fault 两份：可达性 verdict）
  - capabilityView（normal / fault 两份）
  - faultModes
  - reason（抓鸡蛋 normal/fault、端杯子 fault、捏硬币 fault）
  - telemetry（force_reading 四点序列）

输出：window.FALLBACK_DATA = {...} 到 demo-fallback-data.js
运行：.venv/Scripts/python.exe tools/gen_demo_fallback.py
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from eo.actions import build_registry
from eo.crud import OntologyCRUD
from eo.io import load_entities_file
from eo.reasoning import dependency_closure, trace_root_cause
from eo.rules import check_reachability, intercept_action
from eo.views import build_capability_view

FLEET = os.path.join(ROOT, "examples", "fleet.json")


def _graph(store) -> dict:
    nodes = [{"id": n.id, "type": n.type, "label": n.get("label") or n.id,
              "health": n.get("health")} for n in store.nodes()]
    edges = [{"src": e.src, "dst": e.dst, "type": e.type} for e in store.edges()]
    return {"nodes": nodes, "edges": edges}


def _tasks(store) -> list:
    out = []
    for n in store.nodes():
        if n.type != "Task":
            continue
        r = check_reachability(store, n.id)
        assigned = store.out_neighbors(n.id, "assigned_to")
        out.append({"id": n.id, "label": n.get("label") or n.id,
                    "status": n.get("status"), "verdict": r.verdict,
                    "assigned_to": assigned[0].id if assigned else None})
    return sorted(out, key=lambda x: x["id"])


def _fault_modes(store) -> list:
    out = []
    for n in store.nodes():
        if n.type != "FaultMode":
            continue
        out.append({"id": n.id, "mode_code": n.get("mode_code"),
                    "label": n.get("label") or n.id,
                    "affects_bodypart": n.get("affects_bodypart")})
    return sorted(out, key=lambda x: x["id"])


def _reason(store, task_id) -> dict:
    node = store.get_node(task_id)
    r = check_reachability(store, task_id)
    hits = intercept_action(store, task_id)
    dep = dependency_closure(store, task_id)
    rc = trace_root_cause(store, task_id)
    return {
        "task_id": task_id,
        "label": node.get("label") or task_id,
        "verdict": r.verdict,
        "proof": r.proof,
        "problems": r.problems,
        "interceptions": [{"kind": h.kind, "reason": h.reason, "rewrite": h.rewrite}
                          for h in hits],
        "dependency": {"capabilities": dep.capabilities, "parts": dep.parts,
                       "constraints": dep.constraints, "robot": dep.robot},
        "root_cause": [{"entity": c.entity, "entity_type": c.entity_type,
                        "evidence": c.evidence} for c in rc.causes],
    }


def main() -> None:
    # ---- normal 态 ----
    crud = OntologyCRUD()
    crud.load(load_entities_file(FLEET))
    store = crud.store
    normal = {
        "graph": _graph(store),
        "tasks": _tasks(store),
        "capabilityView": build_capability_view(store),
        "faultModes": _fault_modes(store),
        "reason": {
            "eo:task/grasp-egg": _reason(store, "eo:task/grasp-egg"),
            "eo:task/carry-cup": _reason(store, "eo:task/carry-cup"),
            "eo:task/carry-kettle": _reason(store, "eo:task/carry-kettle"),
        },
    }

    # ---- fault 态（注入六维力传感器失效）----
    registry = build_registry(crud)
    registry.execute("fault.report", actor="demo",
                     mode_id="eo:faultmode/force-sensor-failure")
    fault = {
        "graph": _graph(store),
        "tasks": _tasks(store),
        "capabilityView": build_capability_view(store),
        "reason": {
            "eo:task/grasp-egg": _reason(store, "eo:task/grasp-egg"),
            "eo:task/pinch-coin": _reason(store, "eo:task/pinch-coin"),
            "eo:task/carry-cup": _reason(store, "eo:task/carry-cup"),
        },
    }

    fallback = {
        "normal": normal,
        "fault": fault,
        "telemetry": [
            {"entity_ref": "eo:part/ti5/six-axis-force", "metric": "force_reading",
             "value": 12.0, "time": "2026-11-24T10:00:00"},
            {"entity_ref": "eo:part/ti5/six-axis-force", "metric": "force_reading",
             "value": 11.5, "time": "2026-11-24T10:00:01"},
            {"entity_ref": "eo:part/ti5/six-axis-force", "metric": "force_reading",
             "value": 9.0, "time": "2026-11-24T10:00:02"},
            {"entity_ref": "eo:part/ti5/six-axis-force", "metric": "force_reading",
             "value": 4.0, "time": "2026-11-24T10:00:03"},
        ],
    }

    out = os.path.join(ROOT, "demo-fallback-data.js")
    with open(out, "w", encoding="utf-8") as f:
        f.write("// 自动生成，勿手改：tools/gen_demo_fallback.py\n")
        f.write("window.FALLBACK_DATA = ")
        f.write(json.dumps(fallback, ensure_ascii=False))
        f.write(";\n")
    print(f"已生成 {out}（normal 实体 {len(normal['graph']['nodes'])} / "
          f"fault 实体 {len(fault['graph']['nodes'])}）")


if __name__ == "__main__":
    main()
