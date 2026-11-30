# -*- coding: utf-8 -*-
"""本体 CRUD 命令行：Object / Property / Link 操作，全部经 Gate A 校验。

用法示例：
  python cli.py get eo:robot/ti5
  python cli.py list --type Task
  python cli.py create '{"id":"eo:object/pen","type":"Object","label":"笔","weight_kg":0.02,"surface":"dry","created_at":"2026-11-24T10:00:00+08:00"}'
  python cli.py update eo:object/pen '{"weight_kg": 0.03}'
  python cli.py set eo:object/pen surface '"rough"'          # 值按 JSON 解析
  python cli.py unset eo:object/pen surface
  python cli.py link eo:robot/ti5 eo:part/ti5/new-part has_part
  python cli.py unlink eo:task/carry-cup eo:robot/ti5 assigned_to
  python cli.py delete eo:object/pen [--physical]
  python cli.py validate
  python cli.py export [--out generated/now.jsonld]

状态文件：--file（默认 state/ontology.json；不存在时从 examples/fleet.json 初始化）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, List, Optional

from .crud import CRUDError, OntologyCRUD, ValidationError

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_STATE = os.path.join(ROOT, "state", "ontology.json")
INITIAL_DATA = os.path.join(ROOT, "examples", "fleet.json")


def _parse_json(s: str) -> Any:
    if s.startswith("@"):  # @file.json
        with open(s[1:], encoding="utf-8") as f:
            return json.load(f)
    return json.loads(s)


def _load(args) -> OntologyCRUD:
    crud = OntologyCRUD()
    if os.path.exists(args.file):
        with open(args.file, encoding="utf-8") as f:
            entities = json.load(f)
    else:
        with open(INITIAL_DATA, encoding="utf-8") as f:
            entities = json.load(f)
        print(f"[state] {args.file} 不存在，从 examples/fleet.json 初始化")
    crud.load(entities)
    return crud


def _save(crud: OntologyCRUD, args) -> None:
    os.makedirs(os.path.dirname(args.file), exist_ok=True)
    with open(args.file, "w", encoding="utf-8") as f:
        json.dump(list(crud.entities.values()), f, ensure_ascii=False, indent=2)


def _run(crud: OntologyCRUD, args, fn, save: bool = True, ok_msg: Optional[str] = None) -> int:
    try:
        fn()
    except CRUDError as e:
        print(f"✗ 操作拒绝：{e}")
        return 1
    except ValidationError as e:
        print(e.report)
        print("✗ 写操作未落地（状态不变）")
        return 1
    if save:
        _save(crud, args)
    if ok_msg:
        print(ok_msg)
    return 0


def cmd_get(crud, args) -> int:
    def fn():
        ent = crud.get(args.id)
        if ent is None:
            print(f"✗ 实体 {args.id} 不存在")
        else:
            print(json.dumps(ent, ensure_ascii=False, indent=2))
    return _run(crud, args, fn, save=False)


def cmd_list(crud, args) -> int:
    def fn():
        where = {}
        if args.where:
            for kv in args.where.split(","):
                k, _, v = kv.partition("=")
                where[k.strip()] = _parse_json(v.strip())
        ents = crud.list(type=args.type, where=where)
        print(f"{len(ents)} 个实体：")
        for e in ents:
            print(f"  {e['id']:42s} {e['type']:16s} {e.get('label', '')}")
    return _run(crud, args, fn, save=False)


def cmd_create(crud, args) -> int:
    ent = _parse_json(args.entity)
    return _run(crud, args, lambda: crud.create(ent),
                ok_msg=f"✓ 已创建 {ent.get('id')}（{ent.get('type')}）")


def cmd_update(crud, args) -> int:
    return _run(crud, args, lambda: crud.update(args.id, _parse_json(args.patch)),
                ok_msg=f"✓ 已更新 {args.id}")


def cmd_set(crud, args) -> int:
    return _run(crud, args, lambda: crud.set_property(args.id, args.slot, _parse_json(args.value)),
                ok_msg=f"✓ 已设置 {args.id}.{args.slot}")


def cmd_unset(crud, args) -> int:
    return _run(crud, args, lambda: crud.unset_property(args.id, args.slot),
                ok_msg=f"✓ 已移除 {args.id}.{args.slot}")


def cmd_link(crud, args) -> int:
    return _run(crud, args, lambda: crud.link(args.src, args.dst, args.type),
                ok_msg=f"✓ 已建立 {args.src} --{args.type}--> {args.dst}")


def cmd_unlink(crud, args) -> int:
    return _run(crud, args, lambda: crud.unlink(args.src, args.dst, args.type),
                ok_msg=f"✓ 已移除 {args.src} --{args.type}--> {args.dst}")


def cmd_delete(crud, args) -> int:
    mode = "物理删除" if args.physical else "软删除（deprecated）"
    return _run(crud, args, lambda: crud.delete(args.id, physical=args.physical),
                ok_msg=f"✓ 已删除 {args.id}（{mode}）")


def cmd_validate(crud, args) -> int:
    report = crud.validate()
    print(report)
    return 0 if report.conforms else 1


def cmd_jsonld_validate(crud, args) -> int:
    from .jsonld import validate_jsonld
    report = validate_jsonld(crud.store, types=args.types, ids=args.ids)
    print(report)
    return 0 if report.conforms else 1


def cmd_export(crud, args) -> int:
    path = args.out or os.path.join(ROOT, "generated", "current.jsonld")
    types = args.types.split(",") if args.types else None
    ids = args.ids.split(",") if args.ids else None
    doc = crud.export_jsonld(path, types=types, ids=ids)
    print(f"已导出 {path}（{len(doc['@graph'])} 个实体"
          + (f"，types={types}" if types else "")
          + (f"，ids 切片" if ids else "") + "）")
    return 0


def cmd_dtc(crud, args) -> int:
    """接收 DTC → 图推理：根因 + 级联告警 + 安全约束判断。"""
    import json
    from .diagnosis import diagnosis_text, receive_dtc

    fleet = json.load(open(os.path.join(ROOT, "examples", "fleet.json"), encoding="utf-8"))
    faults = json.load(open(os.path.join(ROOT, "examples", "faults.json"), encoding="utf-8"))
    d = receive_dtc(fleet + faults, args.code)
    print(diagnosis_text(d))
    return 0 if d is not None else 1


def cmd_obd(crud, args) -> int:
    """OBD 诊断服务：上报多个 DTC，合并故障链路推理。"""
    import json
    from .obd import OBDService, report_text

    fleet = json.load(open(os.path.join(ROOT, "examples", "fleet.json"), encoding="utf-8"))
    faults = json.load(open(os.path.join(ROOT, "examples", "faults.json"), encoding="utf-8"))
    svc = OBDService(fleet + faults)
    for code in args.codes:
        if svc.report(code) is None:
            print(f"✗ 未知 DTC {code}")
            return 1
    print(report_text(svc.diagnose()))
    return 0


def cmd_samples(crud, args) -> int:
    """扩充 Demo 样例演示（故障链路 / 时序 / Action 用例）。"""
    from .samples import run_samples, samples_text
    print(samples_text(run_samples(os.path.join(ROOT, "examples"))))
    return 0


def cmd_flow(crud, args) -> int:
    """完整业务链路全流程演示（一键串联端到端闭环）。"""
    from .flow import flow_text, run_flow
    steps = run_flow(os.path.join(ROOT, "examples", "fleet.json"),
                     task_id=args.task, dtc=args.dtc)
    print(flow_text(steps))
    return 0


def cmd_evaluate(crud, args) -> int:
    """故障溯源评测报告（一致性 + 根因准确交叉验证）。"""
    import json
    from .evaluation import evaluate, report_text

    fleet = json.load(open(os.path.join(ROOT, "examples", "fleet.json"), encoding="utf-8"))
    faults = json.load(open(os.path.join(ROOT, "examples", "faults.json"), encoding="utf-8"))
    report = evaluate(fleet + faults,
                      task_ids=args.tasks.split(",") if args.tasks else None)
    print(report_text(report))
    return 0 if not report.inconsistencies and not report.root_cause_misses else 1


def cmd_dataset(crud, args) -> int:
    """生成带语义标签的数据集（本体导入 + 故障注入 + 规则推理 → 标注样本）。"""
    import json
    from .dataset import export_dataset, generate_labeled_dataset

    fleet = json.load(open(os.path.join(ROOT, "examples", "fleet.json"), encoding="utf-8"))
    faults = json.load(open(os.path.join(ROOT, "examples", "faults.json"), encoding="utf-8"))
    samples = generate_labeled_dataset(
        fleet + faults,
        task_ids=args.tasks.split(",") if args.tasks else None,
        fault_modes=args.modes.split(",") if args.modes else None,
    )
    if args.out:
        export_dataset(samples, args.out, format=args.format)
        print(f"✓ 生成 {len(samples)} 条语义标注样本 → {args.out}（{args.format}）")
    else:
        print(f"✓ 生成 {len(samples)} 条语义标注样本，示例：")
        for s in samples[:4]:
            print(f"  {s['id']:52s} verdict={s['verdict']:10s} "
                  f"affected={str(s['affected']):5s} 失效={len(s['lost_capabilities'])}")
    return 0


def cmd_hardware_build(crud, args) -> int:
    """硬件蓝图 → 本体 Object/Link/绑定 Action 自动生成（Gate A 校验）。"""
    from .hardware import build_from_blueprint, load_blueprint

    bp = load_blueprint(args.blueprint)
    hw_crud, registry = build_from_blueprint(bp)
    types: dict = {}
    for n in hw_crud.store.nodes():
        types[n.type] = types.get(n.type, 0) + 1
    print(f"✓ 硬件蓝图 → 本体：{len(hw_crud.entities)} 实体（{types}），"
          f"{len(hw_crud.store.edges())} 条 Link")
    print(f"  绑定 Action：{', '.join(sorted(registry.actions))}")
    if args.out:
        hw_crud.export_jsonld(args.out)
        print(f"  已导出 → {args.out}")
    return 0


def cmd_capability(crud, args) -> int:
    """能力字典视图（含部件硬件规格），输出给存量调度中台。"""
    import json
    from .capability import build_capability_dictionary

    d = build_capability_dictionary(crud.store, robot_id=args.robot)
    print(json.dumps(d, ensure_ascii=False, indent=2))
    return 0


def cmd_align(crud, args) -> int:
    """本体字段 vs 平台 Robot 模型字段对齐校验。"""
    from .capability import alignment_report_text, validate_field_alignment

    print(alignment_report_text(validate_field_alignment()))
    return 0


def cmd_view(crud, args) -> int:
    from .views import build_capability_view, view_as_jsonld
    view = build_capability_view(crud.store, robot_id=args.robot)
    if args.jsonld:
        doc = view_as_jsonld(view)
        out = json.dumps(doc, ensure_ascii=False, indent=2)
    else:
        out = json.dumps(view, ensure_ascii=False, indent=2)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"已导出能力视图 → {args.out}")
    else:
        print(out)
    return 0


def cmd_action_list(crud, args) -> int:
    from .actions import build_registry
    reg = build_registry(crud)
    for a in reg.list():
        print(f"  {a['name']:22s} {a['description']}")
        print(f"       params={a['params']}  targets={a['targets']}")
    return 0


def cmd_platform_telemetry(crud, args) -> int:
    """本体 → 平台 TelemetryPayload（docs/06 桥接；演示遥测，生产读 TimescaleDB）。"""
    from .platform import build_platform_telemetry
    from .timeseries import SqliteTelemetryStore
    from .timeseries.binding import BindingRegistry

    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-25T10:00:00")
    ts.insert("eo:part/ti5/six-axis-force", "force_reading", 4.0, "2026-11-25T10:00:01")
    ts.insert("eo:part/ti5/wrist", "joint_angle", 32.0, "2026-11-25T10:00:01")
    bindings = BindingRegistry(crud.store, ts)
    payload = build_platform_telemetry(crud.store, ts, bindings, args.robot)
    if payload is None:
        print(f"✗ 机器人 {args.robot} 不存在")
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_intercept(crud, args) -> int:
    from .rules import intercept_report
    report = intercept_report(crud.store, args.id)
    if report.allowed:
        print(f"✓ {args.id} 无拦截，放行执行")
    else:
        print(f"⛔ {args.id} 触发 {len(report.interceptions)} 项拦截：")
        for h in report.interceptions:
            print(f"  [{h.kind}] {h.reason}")
            print(f"      → 改写：{h.rewrite}")
    return 0


def cmd_permission(crud, args) -> int:
    """任务执行权限判断（Link 可达性 + Action 拦截/下发权限）。"""
    from .actions import build_registry
    from .permission import check_execution_permission, permission_text

    registry = build_registry(crud)
    p = check_execution_permission(crud.store, args.id, registry=registry)
    print(permission_text(p))
    return 0 if p.allowed else 1


def cmd_path(crud, args) -> int:
    from .graph.traversal import format_path, shortest_path
    path = shortest_path(crud.store, args.src, args.dst)
    if path is None:
        print(f"✗ {args.src} 与 {args.dst} 之间无路径")
        return 1
    print(f"最短路径（{len(path)} 条边）：")
    print("  " + format_path(path))
    return 0


def cmd_root_cause(crud, args) -> int:
    from .reasoning import trace_root_cause
    report = trace_root_cause(crud.store, args.id)
    print(report)
    return 0 if report.causes else 1


def cmd_deps(crud, args) -> int:
    from .reasoning import dependency_closure
    d = dependency_closure(crud.store, args.id)
    print(f"依赖闭包 {d.task_id}：")
    print(f"  能力 {len(d.capabilities)} 项：{d.capabilities}")
    print(f"  部件 {len(d.parts)} 项：{d.parts}")
    print(f"  约束 {len(d.constraints)} 项：{d.constraints}")
    print(f"  机器人：{d.robot}")
    return 0


def cmd_inspect(crud, args) -> int:
    """调试图查询（逐步遍历）+ 根源故障 vs 派生告警分类。"""
    from .inspect import classify_faults, trace_dependency

    t = trace_dependency(crud.store, args.id)
    print(f"调试图查询（{t.query}）：")
    for s in t.steps:
        print(f"  {s}")

    c = classify_faults(crud.store)
    print(f"\n根源故障（{len(c.root_faults)}）：")
    for r in c.root_faults:
        print(f"  {r['type']} {r['entity']} {r.get('label', '')}")
    print(f"派生告警（{len(c.derived_alarms)}）：")
    for d in c.derived_alarms:
        print(f"  {d['type']} {d['entity']} {d.get('label', '')}")
    return 0


def cmd_consistency(crud, args) -> int:
    """本体全链路一致性校验：Schema → 规则 → 时序 → 导出 四层互相印证。"""
    from .consistency import check_consistency, report_text
    from .timeseries import SqliteTelemetryStore
    from .timeseries.binding import BindingRegistry

    ts = SqliteTelemetryStore(":memory:")
    ts.insert("eo:robot/ti5", "battery", 86.0, "2026-11-25T10:00:00")
    ts.insert("eo:part/ti5/six-axis-force", "force_reading", 4.0, "2026-11-25T10:00:01")
    ts.insert("eo:part/ti5/wrist", "joint_angle", 32.0, "2026-11-25T10:00:01")
    bindings = BindingRegistry(crud.store, ts)
    report = check_consistency(crud.store, telemetry=ts, bindings=bindings)
    print(report_text(report))
    return 0 if report.all_pass else 1


def cmd_action(crud, args) -> int:
    from .actions import build_registry
    reg = build_registry(crud)
    params = _parse_json(args.params)
    result = reg.execute(args.action, actor=args.actor or "cli", **params)
    if result is None:
        print(f"✗ 未知动作 {args.action}（用 action-list 查看）")
        return 1
    for m in result.messages:
        print(f"  {m}")
    if not result.ok:
        return 1
    _save(crud, args)
    print(f"✓ {result.action} 完成（审计 {result.audit_log_id}）")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="具身本体论 · Object/Property/Link CRUD")
    parser.add_argument("--file", default=DEFAULT_STATE, help="状态文件（JSON）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("get", help="读实体"); p.add_argument("id")
    p = sub.add_parser("list", help="列实体")
    p.add_argument("--type", help="ObjectType 过滤")
    p.add_argument("--where", help="属性等值过滤，如 status=\"pending\"")
    p = sub.add_parser("create", help="新建实体（JSON 或 @file）"); p.add_argument("entity")
    p = sub.add_parser("update", help="更新实体（补丁 JSON）")
    p.add_argument("id"); p.add_argument("patch")
    p = sub.add_parser("set", help="设置属性（值按 JSON 解析）")
    p.add_argument("id"); p.add_argument("slot"); p.add_argument("value")
    p = sub.add_parser("unset", help="移除属性"); p.add_argument("id"); p.add_argument("slot")
    p = sub.add_parser("link", help="建立关系"); p.add_argument("src"); p.add_argument("dst"); p.add_argument("type")
    p = sub.add_parser("unlink", help="移除关系"); p.add_argument("src"); p.add_argument("dst", nargs="?")
    p.add_argument("--type")
    p = sub.add_parser("delete", help="删除实体")
    p.add_argument("id"); p.add_argument("--physical", action="store_true", help="物理删除（默认软删除）")
    sub.add_parser("validate", help="全量校验（Gate C）")
    p = sub.add_parser("jsonld-validate", help="JSON-LD 输出校验（结构+round-trip+SHACL）")
    p.add_argument("--types")
    p.add_argument("--ids")
    p = sub.add_parser("export", help="导出 JSON-LD（支持过滤切片）")
    p.add_argument("--out")
    p.add_argument("--types", help="只导出这些 ObjectType（逗号分隔）")
    p.add_argument("--ids", help="只导出这些实体 id + 其直接引用（一跳）")
    p = sub.add_parser("view", help="导出本体能力视图（给调度中台）")
    p.add_argument("--robot", help="只含指定机器人")
    p.add_argument("--jsonld", action="store_true", help="输出 JSON-LD（否则纯 JSON）")
    p.add_argument("--out")
    p = sub.add_parser("capability", help="能力字典视图（含部件硬件规格）")
    p.add_argument("--robot")
    p = sub.add_parser("align", help="本体字段 vs 平台 Robot 字段对齐校验")
    sub.add_parser("action-list", help="列出受控动作（ActionType 注册表）")
    p = sub.add_parser("action", help="执行受控动作")
    p.add_argument("action"); p.add_argument("params", help="参数 JSON")
    p.add_argument("--actor", default="cli")
    p = sub.add_parser("intercept", help="动作拦截检查（Gate B）"); p.add_argument("id")
    p = sub.add_parser("permission", help="任务执行权限（Link 可达性 + Action 拦截/下发）")
    p.add_argument("id")
    p = sub.add_parser("path", help="两点最短路径查询")
    p.add_argument("src"); p.add_argument("dst")
    p = sub.add_parser("root-cause", help="故障根因溯源（症状→因果链→根因）")
    p.add_argument("id", help="症状 id（任务或能力）")
    p = sub.add_parser("deps", help="任务依赖闭包（能力/部件/约束/机器人）")
    p.add_argument("id")
    p = sub.add_parser("inspect", help="调试图查询 + 根源/派生告警分类")
    p.add_argument("id", help="任务 id")
    sub.add_parser("consistency", help="本体全链路一致性校验（Schema→规则→时序→导出）")
    p = sub.add_parser("platform-telemetry", help="本体 → 平台遥测桥接（docs/06）")
    p.add_argument("--robot", default="eo:robot/ti5")
    p = sub.add_parser("hardware-build", help="硬件蓝图 → 本体的自动生成")
    p.add_argument("--blueprint", default="hardware/ti5.yaml", help="硬件蓝图文件")
    p.add_argument("--out")
    p = sub.add_parser("dataset", help="生成带语义标签的数据集")
    p.add_argument("--tasks", help="任务 id（逗号分隔）")
    p.add_argument("--modes", help="故障模式（逗号分隔）")
    p.add_argument("--format", choices=["json", "jsonl"], default="json")
    p.add_argument("--out")
    p = sub.add_parser("evaluate", help="故障溯源评测报告（一致性+根因准确）")
    p.add_argument("--tasks", help="任务 id（逗号分隔）")
    p = sub.add_parser("flow", help="完整业务链路全流程演示（一键串联）")
    p.add_argument("--task", default="eo:task/grasp-egg", help="演示任务 id")
    p.add_argument("--dtc", default="C1001", help="注入的 DTC 故障码")
    sub.add_parser("samples", help="扩充 Demo 样例演示（故障链路/时序/Action 用例）")
    p = sub.add_parser("dtc", help="接收 DTC → 根因+级联告警+安全约束判断")
    p.add_argument("code", help="诊断故障码（如 C1001）")
    p = sub.add_parser("obd", help="OBD 诊断服务：上报多 DTC 合并故障链路推理")
    p.add_argument("codes", nargs="+", help="DTC 码列表（如 C1001 C1003）")

    args = parser.parse_args(argv)
    # hardware-build / dataset 从独立数据源生成，不依赖 state 文件
    if args.cmd == "hardware-build":
        return cmd_hardware_build(None, args)
    if args.cmd == "dataset":
        return cmd_dataset(None, args)
    if args.cmd == "evaluate":
        return cmd_evaluate(None, args)
    if args.cmd == "flow":
        return cmd_flow(None, args)
    if args.cmd == "samples":
        return cmd_samples(None, args)
    if args.cmd == "dtc":
        return cmd_dtc(None, args)
    if args.cmd == "obd":
        return cmd_obd(None, args)
    if args.cmd == "align":
        return cmd_align(None, args)
    try:
        crud = _load(args)
    except ValidationError as e:
        print(e.report)
        return 1

    handlers = {
        "get": cmd_get, "list": cmd_list, "create": cmd_create, "update": cmd_update,
        "set": cmd_set, "unset": cmd_unset, "link": cmd_link, "unlink": cmd_unlink,
        "delete": cmd_delete, "validate": cmd_validate, "jsonld-validate": cmd_jsonld_validate, "export": cmd_export,
        "action": cmd_action, "action-list": cmd_action_list,
        "intercept": cmd_intercept, "permission": cmd_permission, "path": cmd_path, "root-cause": cmd_root_cause,
        "deps": cmd_deps, "inspect": cmd_inspect, "view": cmd_view,
        "capability": cmd_capability, "align": cmd_align, "consistency": cmd_consistency,
        "platform-telemetry": cmd_platform_telemetry,
        "hardware-build": cmd_hardware_build, "dataset": cmd_dataset,
        "evaluate": cmd_evaluate, "dtc": cmd_dtc, "obd": cmd_obd,
    }
    return handlers[args.cmd](crud, args)


if __name__ == "__main__":
    sys.exit(main())
