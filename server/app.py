# -*- coding: utf-8 -*-
"""本体引擎 REST API。

对齐 robot-dispatch-server 风格：/internal/* 走 X-Internal-Token 鉴权
（常量时间比对，未配置/不匹配返回 503，照抄平台的 telemetry.go 模式）。
端点对应 docs/06 §6。

存储由环境变量驱动（eo/storage.py + eo/bootstrap.py）：
  本地：EO_GRAPH_DRIVER=memory + EO_TS_DRIVER=sqlite（内存/SQLite）
  Docker：EO_GRAPH_DRIVER=neo4j + EO_TS_DRIVER=timescale（Neo4j + TimescaleDB）

运行：
  .venv/Scripts/python.exe -m uvicorn server.app:app --host 0.0.0.0 --port 8091
  令牌：环境变量 ONTOLOGY_INTERNAL_TOKEN（默认 test-ontology-token）
"""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from eo.actions import build_registry
from eo.bootstrap import ensure_services, load_world
from eo.crud import CRUDError, OntologyCRUD, ValidationError
from eo.hardware import build_from_blueprint, load_blueprint
from eo.io import load_entities_file
from eo.reasoning import dependency_closure, trace_root_cause
from eo.rules import check_reachability, intercept_action
from eo.storage import make_graph_store, make_telemetry_store
from eo.timeseries.binding import BindingRegistry
from eo.views import build_capability_view
from eo.whatif import WhatIfEngine

INTERNAL_TOKEN = os.environ.get("ONTOLOGY_INTERNAL_TOKEN", "test-ontology-token")

app = FastAPI(title="具身本体论引擎 API", version="1.0.0")

# 演示控制台允许浏览器跨域调用（demo-console.html 可 file:// 打开直连 8091）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---- 装载本体世界（存储由环境变量驱动；图空→播种，非空→持久化回读）----
ensure_services()   # neo4j/timescale 驱动时：等待就绪 + 执行幂等 DDL

store = make_graph_store()
telemetry = make_telemetry_store()

crud = OntologyCRUD(store=store)
_seed = os.environ.get("ONTOLOGY_SEED", str(ROOT / "examples" / "fleet.json"))
load_world(crud, store, _seed)

registry = build_registry(crud)
bindings = BindingRegistry(crud.store, telemetry)
_METRIC_CODES = {n.get("metric_code") for n in crud.store.nodes()
                 if n.type == "TelemetryMetric"}


# ---- 鉴权（对齐平台 X-Internal-Token）----
def auth(x_internal_token: str = Header(default="")) -> bool:
    if not secrets.compare_digest(x_internal_token, INTERNAL_TOKEN):
        raise HTTPException(status_code=503, detail="内部令牌无效或未配置")
    return True


@app.get("/healthz")
def healthz():
    return {"ok": True, "version": "1.0.0", "entities": len(crud.entities)}


# ---- ① 能力视图（平台消费）----
@app.get("/internal/ontology/capability-view")
def capability_view(robot_id: str | None = Query(default=None),
                    _: bool = Depends(auth)):
    return build_capability_view(crud.store, robot_id=robot_id)


# ---- ② 本体写操作（Gate A）----
class EntitiesRequest(BaseModel):
    entities: list[dict] = Field(default_factory=list)
    mode: str = "create"   # create=新建 / update=批量补丁


@app.post("/internal/ontology/entities")
def ingest_entities(req: EntitiesRequest, _: bool = Depends(auth)):
    try:
        if req.mode == "create":
            for e in req.entities:
                crud.create(e)
        else:
            crud.apply(req.entities)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail={
            "violations": [{"focus_node": v.focus_node, "path": v.path,
                            "message": v.message} for v in e.report.violations],
        })
    except CRUDError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"ok": True, "version": crud.version, "count": len(crud.entities)}


# ---- ③ 任务下发（Gate B + 受控动作）----
# 注意：本体 id 含斜杠（eo:task/carry-cup），路径参数用 :path 转换器匹配
@app.post("/internal/ontology/tasks/{task_id:path}/dispatch")
def dispatch_task(task_id: str, _: bool = Depends(auth)):
    result = registry.execute("task.dispatch", actor="platform", task_id=task_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"任务 {task_id} 不存在")
    return {"ok": result.ok, "messages": result.messages,
            "audit_log_id": result.audit_log_id}


# ---- ④ 本体细粒度遥测（测点注册表校验）----
class TelemetryPoint(BaseModel):
    entity_ref: str
    metric_code: str
    value: float
    time: str | None = None


class TelemetryRequest(BaseModel):
    points: list[TelemetryPoint] = Field(default_factory=list)


@app.post("/internal/ontology/telemetry")
def ingest_telemetry(req: TelemetryRequest, _: bool = Depends(auth)):
    for p in req.points:
        if p.metric_code not in _METRIC_CODES:
            raise HTTPException(status_code=422,
                                detail=f"测点 {p.metric_code} 未在 TelemetryMetric 注册表注册")
        telemetry.insert(p.entity_ref, p.metric_code, p.value, p.time)
    return {"ok": True, "count": len(req.points)}


# ---- ⑤ 演示控制台补充端点（实时交互，读图 + 注入故障 + 重置）----

@app.get("/internal/ontology/tasks")
def list_tasks(_: bool = Depends(auth)):
    """任务列表（verdict 实时计算，供演示控制台展示当前可达性）。"""
    out = []
    for n in crud.store.nodes():
        if n.type != "Task":
            continue
        r = check_reachability(crud.store, n.id)
        assigned = crud.store.out_neighbors(n.id, "assigned_to")
        out.append({
            "id": n.id,
            "label": n.get("label") or n.id,
            "status": n.get("status"),
            "verdict": r.verdict,
            "assigned_to": assigned[0].id if assigned else None,
        })
    return sorted(out, key=lambda x: x["id"])


@app.get("/internal/ontology/fault-modes")
def list_fault_modes(_: bool = Depends(auth)):
    """故障模式库列表（供演示控制台选择注入）。"""
    out = []
    for n in crud.store.nodes():
        if n.type != "FaultMode":
            continue
        out.append({
            "id": n.id,
            "mode_code": n.get("mode_code"),
            "label": n.get("label") or n.id,
            "affects_bodypart": n.get("affects_bodypart"),
        })
    return sorted(out, key=lambda x: x["id"])


@app.get("/internal/ontology/graph")
def get_graph(_: bool = Depends(auth)):
    """本体图（节点 + 边），供演示控制台画图。"""
    nodes = [{"id": n.id, "type": n.type, "label": n.get("label") or n.id,
              "health": n.get("health")} for n in crud.store.nodes()]
    edges = [{"src": e.src, "dst": e.dst, "type": e.type} for e in crud.store.edges()]
    return {"nodes": nodes, "edges": edges}


class FaultRequest(BaseModel):
    mode_id: str


@app.post("/internal/ontology/faults")
def inject_fault(req: FaultRequest, _: bool = Depends(auth)):
    """按故障模式库注入故障（fault.report 受控动作 → 建事件 + 部件置 fault + 传播）。"""
    result = registry.execute("fault.report", actor="demo", mode_id=req.mode_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"故障模式 {req.mode_id} 不存在")
    return {"ok": result.ok, "messages": result.messages}


@app.post("/internal/ontology/reset")
def reset_world(_: bool = Depends(auth)):
    """重置本体世界：重新装载 seed（清掉演示注入的故障/审计）+ 清空遥测数据。"""
    global _METRIC_CODES
    crud.load(load_entities_file(_seed))
    telemetry.clear()   # 同时清空 TimescaleDB 遥测，避免时序曲线跨演示累积
    _METRIC_CODES = {n.get("metric_code") for n in crud.store.nodes()
                     if n.type == "TelemetryMetric"}
    return {"ok": True, "count": len(crud.entities)}


# ---- ⑥ 推理可视化 + 剧本回放的数据端点 ----

@app.get("/internal/ontology/telemetry")
def get_telemetry(entity_ref: str | None = Query(default=None),
                  metric: str | None = Query(default=None),
                  _: bool = Depends(auth)):
    """查询时序测点（读 TimescaleDB），供前端画遥测曲线。"""
    rows = telemetry.query(entity_ref=entity_ref, metric=metric)
    return [{"entity_ref": r.entity_ref, "metric": r.metric,
             "value": r.value, "time": r.time} for r in rows]


@app.get("/internal/ontology/reason/{task_id:path}")
def reason_task(task_id: str, _: bool = Depends(auth)):
    """任务完整推理：可达性证明链 + 拦截 + 依赖闭包 + 根因回溯（推理可视化数据源）。"""
    node = crud.store.get_node(task_id)
    if node is None or node.type != "Task":
        raise HTTPException(status_code=404, detail=f"任务 {task_id} 不存在")
    r = check_reachability(crud.store, task_id)
    hits = intercept_action(crud.store, task_id)
    dep = dependency_closure(crud.store, task_id)
    rc = trace_root_cause(crud.store, task_id)
    return {
        "task_id": task_id,
        "label": node.get("label") or task_id,
        "verdict": r.verdict,
        "proof": r.proof,
        "problems": r.problems,
        "interceptions": [{"kind": h.kind, "reason": h.reason, "rewrite": h.rewrite}
                          for h in hits],
        "dependency": {
            "capabilities": dep.capabilities,
            "parts": dep.parts,
            "constraints": dep.constraints,
            "robot": dep.robot,
        },
        "root_cause": [{"entity": c.entity, "entity_type": c.entity_type,
                        "evidence": c.evidence} for c in rc.causes],
    }


# ---- ⑦ 硬件本体视图（22 关节 + 真实 URDF 物理参数，独立于 fleet.json）----

_hardware_graph = None   # 懒加载缓存：硬件本体（只读，不随 CRUD 变化）


@app.get("/internal/ontology/hardware-view")
def hardware_view(_: bool = Depends(auth)):
    """硬件本体：从 hardware/ti5.yaml 蓝图生成 22 关节 + 真实物理参数。

    与 fleet.json 的世界数据（功能抽象 BodyPart）并存，展示更细的物理层级。
    """
    global _hardware_graph
    if _hardware_graph is None:
        bp = load_blueprint(str(ROOT / "hardware" / "ti5.yaml"))
        hw_crud, _ = build_from_blueprint(bp)
        nodes = []
        for n in hw_crud.store.nodes():
            node = {"id": n.id, "type": n.type,
                    "label": n.get("label") or n.id, "health": n.get("health")}
            for slot in ("dof", "torque_limit_nm", "grip_force_n", "load_capacity_kg",
                         "max_speed_ms", "weight_kg",
                         "com_x", "com_y", "com_z",
                         "inertia_ixx", "inertia_ixy", "inertia_ixz",
                         "inertia_iyy", "inertia_iyz", "inertia_izz",
                         "joint_limit_lower", "joint_limit_upper", "velocity_limit"):
                v = n.get(slot)
                if v is not None:
                    node[slot] = v
            nodes.append(node)
        edges = [{"src": e.src, "dst": e.dst, "type": e.type}
                 for e in hw_crud.store.edges()]
        _hardware_graph = {"nodes": nodes, "edges": edges}
    return _hardware_graph


# ---- ⑧ What-if 反事实推演（通用化）----

class WhatIfRequest(BaseModel):
    changes: list[dict] = Field(default_factory=list)


@app.post("/internal/ontology/what-if")
def what_if(req: WhatIfRequest, _: bool = Depends(auth)):
    """反事实推演：应用假设变更，重推，对比当前世界（不落库、不改原世界）。

    changes 示例：[{"id": "eo:part/ti5/arm", "health": "fault"}]
    """
    wi = WhatIfEngine(crud)
    return wi.counterfactual(req.changes).to_dict()
