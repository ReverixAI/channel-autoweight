# 2026-12-29 同步线上 GPT/CC 调权基线并恢复 90 分钟调权

Groove 于 2026-12-29 09:50（北京时间）问：「每90mins的调权重为何停了？？？？请立刻开始」。

停止原因：2026-12-27 15:02（北京时间）起，线上 GPT/CC 渠道和模型相对 2026-12-27 02:50 的 12 渠道 / 102 权能基线发生增减，写前护栏以 `scope_cardinality_drift` 停止，未写生产。最后一次成功调权是 2026-12-27 13:27（北京时间）。

本次把控制器范围同步到当前启用的 default 组 GPT/CC 渠道：13 渠道 / 110 权能。

- GPT（8 渠道 / 46 权能）：#2 [SWBS]-GPT-0.16（8）、#23 [BL]-GPT-0.13（6）、#26 [KRL]-GPT-0.15（8）、#73 [HL]-GPT-0.13（8）、#108 [BL]-GPT-0.10（6）、#110 [MDKJ]-GPT-0.12（4）、#113 [WL]-GPT-0.12-6.1T（1）、#116 [O10]-GPT-0.10（5）。
- CC（5 渠道 / 64 权能）：#67 [BL]-CC-1.1（13）、#68 [HL]-CC-1.1（12）、#72 [HL]-CC-0.9（11）、#106 [MDKJ]-CC-0.9（15）、#114 [O10]-CC-0.9（13）。
- 相对旧基线新增渠道：#26、#108、#110。新增权能：#73 gpt-6.3-astra。
- 相对旧基线移除：已不存在的 #115、#117；#116 的 gpt-6.2-sol、gpt-6.3-astra；#72 的 claude-haiku-4-5。
- 未纳入：#99 [HL]-CC-1.4-Reverie（分组 anthropic-reverie，不是 default）、停用的 #111、图像/Gemini/Kimi/MiniMax/Grok 等非 GPT/CC 渠道。#112 已删除。

新授权名单：`/workspace/ops/channel-weight-only/authorization/20261229-0950+0800-live110-fiberstate55432-per-model-ability-keys.json`（SHA256 `ff9d4841b3f5bc86e003f20431731545b37c4a2960869b00be965ef5c7ea21b7`）。

同步只改控制器本地基线、STATE 快照和测试夹具（原夹具渠道 #117 已不存在，改为 #26），没有在同步步骤写生产。#26 的 cap 20 条目保持 enabled=false，不生效；#78 cap 0 不变；GPT/CC 常规上限仍为 50。

随后正式执行 `rb8.py --apply`：运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261229-095217+0800`，监测窗 2026-12-29 08:52:18 至 09:52:18（北京时间），abilities.weight 变更 9 行，channels.weight 不变，写后独立回读一致，账本 ordinal 384。
