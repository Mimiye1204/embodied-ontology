# -*- coding: utf-8 -*-
"""增量扩展 fleet.json：加入 22 个物理关节（不替代现有功能部件）。

关键设计（不破坏现有 163 处引用）：
  - 现有 8 个功能部件（base/leg/waist/arm/wrist/six-axis-force/dexterous-hand/head）
    id、引用、能力提供 全部不变。
  - 新增 22 个物理关节，挂到功能部件下（part_of），带真实 URDF 物理参数。
  - 22 关节【不提供能力】——纯物理细节节点，因此能力推理/故障传播/测试断言零影响。

关节 → 功能部件 挂载：
  fold-r/p1/p2/p3 → leg（折叠腿）
  waist-y        → waist（腰）
  l-* / r-*      → arm（左臂/右臂各 7 关节，都挂在单臂抽象 arm 下）
  neck-y/p/r     → head（颈 3 关节）
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from eo.hardware import load_physics

FLEET = os.path.join(ROOT, "examples", "fleet.json")
PHYSICS = os.path.join(ROOT, "hardware", "ti5_physics.yaml")

# joint_id → 大写的关节名（label 用）
JOINT_LABEL = {
    "fold-r": "Fold_R", "fold-p1": "Fold_P1", "fold-p2": "Fold_P2", "fold-p3": "Fold_P3",
    "waist-y": "WAIST_Y",
    "l-shoulder-p": "L_SHOULDER_P", "l-shoulder-r": "L_SHOULDER_R",
    "l-shoulder-y": "L_SHOULDER_Y", "l-elbow-y": "L_ELBOW_Y",
    "l-wrist-p": "L_WRIST_P", "l-wrist-y": "L_WRIST_Y", "l-wrist-r": "L_WRIST_R",
    "r-shoulder-p": "R_SHOULDER_P", "r-shoulder-r": "R_SHOULDER_R",
    "r-shoulder-y": "R_SHOULDER_Y", "r-elbow-y": "R_ELBOW_Y",
    "r-wrist-p": "R_WRIST_P", "r-wrist-y": "R_WRIST_Y", "r-wrist-r": "R_WRIST_R",
    "neck-y": "NECK_Y", "neck-p": "NECK_P", "neck-r": "NECK_R",
}


def parent_of(joint_id: str) -> str:
    if joint_id.startswith("fold"):
        return "eo:part/ti5/leg"
    if joint_id == "waist-y":
        return "eo:part/ti5/waist"
    if joint_id.startswith("l-") or joint_id.startswith("r-"):
        return "eo:part/ti5/arm"
    if joint_id.startswith("neck"):
        return "eo:part/ti5/head"
    return ""


def main():
    physics = load_physics(PHYSICS)   # 返回 {joint_id: {物理参数}}
    with open(FLEET, encoding="utf-8") as f:
        fleet = json.load(f)

    created_at = "2026-11-20T08:00:00+08:00"
    added = []
    for joint_id, params in physics.items():
        parent = parent_of(joint_id)
        if not parent:
            continue
        entity = {
            "id": f"{parent}/{joint_id}",
            "type": "BodyPart",
            "label": f"{JOINT_LABEL.get(joint_id, joint_id)} 关节",
            "health": "ok",
            "part_of": parent,
            "created_at": created_at,
        }
        # 真实物理参数（质量/重心/惯性/限位/限速/额定扭矩）
        entity.update({k: v for k, v in params.items() if v is not None})
        added.append(entity)

    new_fleet = fleet + added
    with open(FLEET, "w", encoding="utf-8") as f:
        json.dump(new_fleet, f, ensure_ascii=False, indent=2)

    body_count = sum(1 for e in new_fleet if e["type"] == "BodyPart")
    print(f"新增 {len(added)} 个物理关节")
    print(f"fleet.json 总实体: {len(new_fleet)}（BodyPart {body_count}）")


if __name__ == "__main__":
    main()
