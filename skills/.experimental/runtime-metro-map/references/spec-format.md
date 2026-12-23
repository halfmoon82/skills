# JSON 规格格式与绘图规范

两个脚本都是纯 Python 标准库、零依赖。`assets/example-broken.json`（断线示例）与 `assets/example-fixed.json`（修复对照）包含全部字段，可以直接拿来改。

## 1. `check_wiring.py` 读取的字段

```json
{
  "rejection_marker": "没有写可以发",
  "rules": [
    {
      "name": "rule-id-1",
      "schedule": "0 8 * * *",
      "listen": ["上游事件类型A"],
      "emits": ["本规则允许发出的回执事件B", "window.due.*"],
      "script_events": ["脚本在该规则下回执实际会发的事件B", "脚本会发但未放行的事件X"]
    }
  ],
  "external_sources": ["外部系统直接POST进总线的事件类型（不走规则emits闸口）"],
  "targets": [
    {"name": "目标名称1", "rule": "希望可达的规则名"},
    {"name": "目标名称2", "event": "希望能在总线上出现的事件类型"}
  ],
  "run_rejections": ["从运行记录收集的拒绝字段字符串或对象"]
}
```

字段约定：
- `schedule`：非空字符串（cron）或 `true` 表示有定时触发源；事件型规则填 `false` 或留空。
- `listen`：规则 `when.types` 监听的事件类型列表。匹配支持末尾 `*` 通配（如 `window.due.*`）。
- `emits`：规则的回执事件白名单。**空数组、缺省或 `null` 一律按「不放行任何回执事件」处理**（对应常见总线 `if (rule?.emits && typeMatches(...))` 实现）。
- `script_events`：该规则对应脚本入口**实际会在回执里产出**的事件类型列表（建议由假 runner 测试收集，不要直接抄源码里所有字符串）。
- `no_producer`：某监听类型既无「`emits` 放行它」的脚本生产者，也无匹配的外部源（`script_events` 里有但 `emits` 未放行同样算无有效生产者）。
- `unreachable_targets`：从「有 `schedule` 的规则」与「能被 `external_sources` 直接触发的规则」做 BFS，只沿「被 `emits` 放行的 `script_events`」推进，判断目标 `rule` 或 `event` 是否可达。
- 退出码：有问题返回 1，全部通过返回 0；`--no-fail` 强制返回 0。加 `--fail-on-runtime-rejections` 时 `runtime_rejection_count > 0` 也判失败（适合上线冒烟）。

也支持 `--hub-rules` 直接读 `{"rules": [{"id"/"name","when":{"cron","types"},"emits":{"types"}}]}` 格式，配合 `--script-events` 映射文件使用。

## 2. `render_metro.py` 读取的字段

```json
{
  "title": "图标题",
  "subtitle": "副标题/核查时间与口径说明",
  "width": 1700,
  "height": 1100,
  "lines": [
    {"id": "l1", "num": "1号线", "name": "线路名", "color": "#2563eb", "badge": [80, 120], "desc": "线路走向与核查结论"}
  ],
  "hubs": [
    {"id": "h1", "x": 220, "y": 160, "shape": "perm", "status": "ok", "name": "共享台账库", "sub": "● 表名/路径", "lines": ["l1"], "desc": "枢纽交汇说明", "lx": 220, "ly": 194}
  ],
  "stations": [
    {"id": "s1", "x": 400, "y": 250, "title": "站名", "sub": "角色/时间", "line": "l1", "status": "ok",
     "shape": "ring", "lx": 400, "ly": 214, "anchor": "middle",
     "d": {"from": "入口与触发", "who": "谁处理", "produce": "产出与落库", "consume": "下游消费", "verdict": "闭环判定", "evidence": "现场证据"}}
  ],
  "tracks": [
    {"id": "t1", "line": "l1", "kind": "solid", "pts": [[90, 160], [220, 160], [360, 250]], "label": "可选轨道文字", "lx": 230, "ly": 132}
  ],
  "breaks": [
    {"id": "B01", "title": "断点标题", "severity": "P0", "desc": "机制原因", "evidence": "铁证", "target_type": "hub或st", "target_id": "对应h1或s1"}
  ]
}
```

枚举值：
- `status`（站/枢纽）：`ok`（绿/正常线色）、`partial`（琥珀）、`unreachable`（红）、`stub`（深红）。
- `shape`：
  - `hubs` 里：`perm`（黑双环权威库）、`capsule`（胶囊总线，需给 `y1` 和 `y2`，不给 `y` 也可）、`ring`（角色/普通换乘枢纽，默认）。
  - `stations` 里：`ring`（小圆站，默认）、`terminal`（小圆站+终点竖杠，用于终点站）、`missing`（红虚线方框叉，用于代码缺失断站）、`stub`（红菱形，用于写死假值桩）。
- `tracks[].kind`：`solid`（实线+白色流动短划+跑动列车）、`dashed`（彩色虚线跨轮次支路）、`fake`（琥珀虚线+琥珀列车，表示空转/部分受阻）、`broken`（红灰断线，**不放行列车**，自动在中点最长段画红 ✕ 闸口；可用 `gate: [x, y]` 指定闸口精确坐标）。
- 标签坐标：`lx`、`ly` 是标签标题文字中心/对齐点（`anchor` 支持 `start`/`middle`/`end`），副标签自动放在 `ly + 15`；距离站点超过 38px 会自动画细引线（已设 `pointer-events: none` 不挡点击）。`tracks` 的 `label` 配 `lx/ly` 定位，`broken` 的 `gate` 可手动指定避开轨道文字。

## 3. 自然地铁拓扑的视觉纪律（画错就像泳道）

1. **坐标由数据交换关系决定，不按线分横排。** 把共享库、事件总线、角色交接枢纽先摆在二维空间里，再把各条线的 `pts` 串起来让它们在这些坐标相交。不要让每条线都躺在各自固定的 y 坐标横线上。
2. **只用 0°、45°、90° 轨道几何。** 折点用 45° 斜段过渡再进水平/竖直段（渲染脚本自动做圆角连接），斜线看起来才会像地铁图。
3. **站上轨道，字在轨道上，没有方框。** 站坐标 `x/y` 必须落在其所属直段轨道上；文字用白描边浮出（脚本已内置 halo），远处标签靠引线连回，**不要给标签加白底矩形卡**。
4. **标签零重叠验收。** 生成后在浏览器里跑 `getBBox()` 检查所有可见 `<text>` 两两相交，迭代调整 `lx/ly/anchor` 到 0 重叠；同时检查 0 个 `pageerror`、点击各元素详情面板切换正常。
