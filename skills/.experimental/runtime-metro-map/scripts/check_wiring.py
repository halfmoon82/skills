#!/usr/bin/env python3
"""check_wiring.py — 运行时事件接线与白名单可达性检查（纯标准库）。

检查四类常见问题：
1. allowlist_violations：脚本在回执里会发出的事件，不在规则 emits 白名单内（总线会静默丢弃）。
2. no_producer：规则监听的事件类型在全系统没有任何可放行它的生产者，外部源也不发。
3. unreachable_targets：指定的目标规则/目标事件从定时规则与外部源出发不可达。
4. runtime_rejections：真实运行记录里包含事件白名单拒绝字样（加 --fail-on-runtime-rejections 可做强阻断）。

两种输入方式：
  A. 统一 JSON 规格：python3 check_wiring.py spec.json [--fail-on-runtime-rejections]
  B. 直接读规则库 JSON + 各规则回执事件映射：
     python3 check_wiring.py --hub-rules rules.json --script-events events.json \
       [--external-sources ext.json] [--targets targets.json] [--run-rejections rej.json]
"""
import argparse
import json
import sys


def type_match(pattern, event_type):
    """支持末尾 * 前缀通配，例如 'window.due.*' 匹配 'window.due.us'；'*' 匹配一切。"""
    p, e = str(pattern), str(event_type)
    if p == "*" or e == "*":
        return True
    if p.endswith("*"):
        return e.startswith(p[:-1])
    if e.endswith("*"):
        return p.startswith(e[:-1])
    return p == e


def allowed_by_allowlist(event_type, allow):
    if not allow:
        # 对应常见总线语义：未声明 emits（空或 None）时不放行任何回执事件
        return False
    return any(type_match(p, event_type) for p in allow)


def norm_rule(raw, script_events_map=None):
    rid = raw.get("name") or raw.get("id")
    if not rid:
        raise ValueError("每条规则必须提供 name 或 id")
    when = raw.get("when") or {}
    emits_raw = raw.get("emits")
    if isinstance(emits_raw, dict):
        emits = emits_raw.get("types") or []
    elif isinstance(emits_raw, list):
        emits = emits_raw
    else:
        emits = []
    listen = raw.get("listen")
    if listen is None:
        listen = when.get("types") or []
    sched = raw.get("schedule")
    if sched is None:
        sched = bool(when.get("cron"))
    script_events = raw.get("script_events")
    if script_events is None and script_events_map is not None:
        script_events = script_events_map.get(rid, [])
    return {
        "id": str(rid),
        "scheduled": bool(sched),
        "listen": [str(x) for x in (listen or [])],
        "emits": [str(x) for x in (emits or [])],
        "script_events": [str(x) for x in (script_events or [])],
    }


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_check(rules_raw, external_sources, targets, run_rejections, rejection_marker, script_events_map=None):
    rules = [norm_rule(r, script_events_map) for r in rules_raw]
    by_id = {r["id"]: r for r in rules}
    if len(by_id) != len(rules):
        raise ValueError("规则 id/name 存在重复")

    # 1. 白名单违规（脚本会发但 emits 不放行）
    allowlist_violations = []
    for r in rules:
        for ev in r["script_events"]:
            if not allowed_by_allowlist(ev, r["emits"]):
                allowlist_violations.append({
                    "rule": r["id"], "event": ev,
                    "reason": f"规则 {r['id']} 的回执会产生 {ev}，但 emits 白名单未放行（总线将丢弃）",
                })

    # 2. 监听的事件类型全系统没有可放行它的生产者（外部源也算）
    no_producer = []
    for r in rules:
        for lt in r["listen"]:
            has_script_producer = any(
                allowed_by_allowlist(se, u["emits"]) and type_match(lt, se)
                for u in rules for se in u["script_events"]
            )
            has_ext_producer = any(type_match(lt, s) for s in external_sources)
            if not (has_script_producer or has_ext_producer):
                no_producer.append({"rule": r["id"], "listen": lt})

    # 3. BFS 可达性：从定时规则与外部事件源出发，只沿「白名单放行的回执事件」传播
    reachable = set()
    queue = []
    for r in rules:
        direct_ext = any(type_match(lt, s) for lt in r["listen"] for s in external_sources)
        if r["scheduled"] or direct_ext:
            if r["id"] not in reachable:
                reachable.add(r["id"])
                queue.append(r["id"])

    bus_event_types = list(external_sources)
    while queue:
        uid = queue.pop(0)
        u = by_id[uid]
        for ev in u["script_events"]:
            if not allowed_by_allowlist(ev, u["emits"]):
                continue
            if not any(type_match(ev, b) and type_match(b, ev) for b in bus_event_types):
                bus_event_types.append(ev)
            for v in rules:
                if v["id"] in reachable:
                    continue
                if any(type_match(lt, ev) for lt in v["listen"]):
                    reachable.add(v["id"])
                    queue.append(v["id"])

    unreachable_targets = []
    for t in targets or []:
        tname = t.get("name") or t.get("rule") or t.get("event") or str(t)
        if t.get("rule"):
            ok = t["rule"] in reachable
        elif t.get("event"):
            ok = any(type_match(t["event"], b) or type_match(b, t["event"]) for b in bus_event_types)
        else:
            ok = True
        if not ok:
            unreachable_targets.append({"name": tname, "target": t})

    # 4. 运行记录里的真实白名单拒绝记录
    rej_items = []
    for item in run_rejections or []:
        txt = json.dumps(item, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item)
        if rejection_marker and rejection_marker in txt:
            rej_items.append(txt[:240])

    ok = (not allowlist_violations and not no_producer and not unreachable_targets)
    return {
        "ok": ok,
        "rules_count": len(rules),
        "reachable_rules": sorted(reachable),
        "unreachable_rules": sorted(set(by_id) - reachable),
        "allowlist_violations": allowlist_violations,
        "no_producer": no_producer,
        "unreachable_targets": unreachable_targets,
        "runtime_rejection_count": len(rej_items),
        "runtime_rejection_samples": rej_items[:10],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="事件白名单与可达性接线检查（纯标准库）")
    ap.add_argument("spec", nargs="?", help="统一 JSON 规格路径")
    ap.add_argument("--hub-rules", help="Hub 风格 rules.json 路径")
    ap.add_argument("--script-events", help="JSON 字典：{规则名: [回执实际事件类型...]}")
    ap.add_argument("--external-sources", help="JSON 数组：外部直接注入总线的事件类型")
    ap.add_argument("--targets", help="JSON 数组：[{name, rule} 或 {name, event}]")
    ap.add_argument("--run-rejections", help="JSON 数组：运行记录拒绝字段/字符串列表")
    ap.add_argument("--rejection-marker", default=None, help="拒绝记录匹配子串（默认读 spec 或 '没有写可以发'）")
    ap.add_argument("--fail-on-runtime-rejections", action="store_true",
                    help="运行拒绝记录数 > 0 时也将整体结果判为失败（推荐上线冒烟使用）")
    ap.add_argument("--no-fail", action="store_true", help="即使发现问题也退出码 0（只输出报告）")
    a = ap.parse_args(argv)

    spec = {}
    script_map = load_json(a.script_events) if a.script_events else None
    if a.hub_rules:
        data = load_json(a.hub_rules)
        rules_raw = data.get("rules", data) if isinstance(data, dict) else data
        ext = load_json(a.external_sources) if a.external_sources else []
        targets = load_json(a.targets) if a.targets else []
        run_rej = load_json(a.run_rejections) if a.run_rejections else []
    elif a.spec:
        spec = load_json(a.spec)
        rules_raw = spec.get("rules", [])
        ext = load_json(a.external_sources) if a.external_sources else spec.get("external_sources", [])
        targets = load_json(a.targets) if a.targets else spec.get("targets", [])
        run_rej = load_json(a.run_rejections) if a.run_rejections else spec.get("run_rejections", [])
    else:
        ap.error("需要提供 spec 路径或 --hub-rules")

    marker = a.rejection_marker or spec.get("rejection_marker") or "没有写可以发"
    rep = run_check(rules_raw, ext, targets, run_rej, marker, script_map)
    overall_ok = rep["ok"] and (not a.fail_on_runtime_rejections or rep["runtime_rejection_count"] == 0)
    rep["fail_on_runtime_rejections_applied"] = a.fail_on_runtime_rejections
    rep["ok"] = overall_ok

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    print(
        f"接线检查 {'通过' if overall_ok else '发现断线'}：白名单丢弃 {len(rep['allowlist_violations'])} 处、"
        f"无生产者监听 {len(rep['no_producer'])} 处、不可达目标 {len(rep['unreachable_targets'])} 处、"
        f"运行拒绝记录 {rep['runtime_rejection_count']} 条",
        file=sys.stderr,
    )
    if a.no_fail:
        return 0
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
