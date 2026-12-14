# -*- coding: utf-8 -*-
"""重建 fleet.json：用 hardware 的 22 关节（含真实物理参数）替换 8 个功能抽象部件。

语义决策：
  arm              → left-arm + right-arm（左右对称）
  six-axis-force   → left-six-axis-force + right-six-axis-force（双侧力传感器）
  dexterous-hand   → left-hand + right-hand（双手）
  wrist            → l-wrist-p（腕俯仰关节代表）
  leg              → fold-leg
  head             → waist/neck/head
  waist/base       → 不变

故障模式改为双侧故障（保持 demo 故事线：力传感器失效 → 抓鸡蛋不可达）。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from eo.hardware import build_from_blueprint, load_blueprint

FLEET = os.path.join(ROOT, "examples", "fleet.json")

# 旧功能抽象部件 id → 新硬件部件 id（列表 = 双侧展开）
BODY_MAP = {
    "eo:part/ti5/head": ["eo:part/ti5/waist/neck/head"],
    "eo:part/ti5/arm": ["eo:part/ti5/waist/left-arm", "eo:part/ti5/waist/right-arm"],
    "eo:part/ti5/wrist": ["eo:part/ti5/waist/left-arm/l-wrist-p"],
    "eo:part/ti5/six-axis-force": [
        "eo:part/ti5/waist/left-arm/left-six-axis-force",
        "eo:part/ti5/waist/right-arm/right-six-axis-force"],
    "eo:part/ti5/dexterous-hand": [
        "eo:part/ti5/waist/left-arm/left-hand",
        "eo:part/ti5/waist/right-arm/right-hand"],
    "eo:part/ti5/waist": ["eo:part/ti5/waist"],
    "eo:part/ti5/leg": ["eo:part/ti5/fold-leg"],
    "eo:part/ti5/base": ["eo:part/ti5/base"],
}

# 测点 measures 的映射（单侧代表）
MEASURES_MAP = {
    "eo:part/ti5/six-axis-force": "eo:part/ti5/waist/left-arm/left-six-axis-force",
    "eo:part/ti5/wrist": "eo:part/ti5/waist/left-arm/l-wrist-p",
    "eo:part/ti5/dexterous-hand": "eo:part/ti5/waist/left-arm/left-hand",
}


def expand(old_id: str):
    """旧 id → 新 id 列表（双侧展开）。"""
    if old_id in BODY_MAP:
        return list(BODY_MAP[old_id])
    return [old_id]


def main():
    # ---- 1. 生成 hardware 实体（含物理参数） ----
    hw_crud, _ = build_from_blueprint(load_blueprint(
        os.path.join(ROOT, "hardware", "ti5.yaml")))
    hw_entities = {e["id"]: e for e in hw_crud.entities.values()}

    # ---- 2. 读 fleet.json ----
    with open(FLEET, encoding="utf-8") as f:
        fleet = json.load(f)

    # ---- 3. 分离：BodyPart/Robot/Capability/Constraint 用 hardware；其余保留 fleet ----
    keep_types = {"Site", "Task", "Object", "FaultMode", "FaultEvent",
                  "ActionLog", "TelemetryMetric"}
    kept = [e for e in fleet if e["type"] in keep_types]

    # hardware 的 Robot / BodyPart / Capability / Constraint（含物理参数 + 树路径 id）
    hw_body = [e for e in hw_entities.values() if e["type"] == "BodyPart"]
    hw_robot = [e for e in hw_entities.values() if e["type"] == "Robot"]
    hw_caps = [e for e in hw_entities.values() if e["type"] == "Capability"]
    hw_cons = [e for e in hw_entities.values() if e["type"] == "Constraint"]

    # ---- 4. 更新 kept 里的引用 ----
    for e in kept:
        # FaultMode.affects_bodypart：旧 id → 双侧新 id
        if e["type"] == "FaultMode" and "affects_bodypart" in e:
            ab = e["affects_bodypart"]
            if not isinstance(ab, list):
                ab = [ab]
            new_ab = []
            for old in ab:
                new_ab += expand(old)
            e["affects_bodypart"] = new_ab
        # FaultEvent.affects_bodypart：旧 id → 单侧新 id
        if e["type"] == "FaultEvent" and "affects_bodypart" in e:
            ab = e["affects_bodypart"]
            if isinstance(ab, list):
                new_ab = []
                for old in ab:
                    new_ab += expand(old)
                e["affects_bodypart"] = new_ab
            elif ab in MEASURES_MAP:
                e["affects_bodypart"] = MEASURES_MAP[ab]
            elif ab in BODY_MAP:
                e["affects_bodypart"] = BODY_MAP[ab][0]
        # TelemetryMetric.measures：旧 id → 单侧新 id
        if e["type"] == "TelemetryMetric" and "measures" in e:
            m = e["measures"]
            if m in MEASURES_MAP:
                e["measures"] = MEASURES_MAP[m]
            elif m in BODY_MAP:
                e["measures"] = BODY_MAP[m][0]

    # ---- 5. 合并：Robot + BodyPart + Capability + Constraint（hardware）+ kept ----
    new_fleet = hw_robot + hw_body + hw_caps + hw_cons + kept

    # ---- 6. 输出 ----
    with open(FLEET, "w", encoding="utf-8") as f:
        json.dump(new_fleet, f, ensure_ascii=False, indent=2)

    by_type = {}
    for e in new_fleet:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    print("新 fleet.json 实体总数:", len(new_fleet))
    print("类型分布:", dict(sorted(by_type.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
