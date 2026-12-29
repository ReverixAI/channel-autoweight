# 2026-12-30 排除已停用 #108 [BL]-GPT-0.10 并恢复 90 分钟调权

2026-12-29 23:58（北京时间）的自动调权在写前护栏停止：`#108 [BL]-GPT-0.10` 已停用（status 2），其 6 个 default 权能也全部停用。该轮 `production_write_attempted=false`，未写生产。

Groove 于 2026-12-30 00:08（北京时间）回复：「保持 #108 [BL]-GPT-0.10 停用，把自动调权的范围同步为当前实况并立即恢复调权」。

本次把控制器范围同步为当前启用的 default 组 GPT/CC 渠道，排除已停用的 #108：12 渠道 / 104 权能。

- GPT（7 渠道 / 40 权能）：#2 [SWBS]-GPT-0.16（8）、#23 [BL]-GPT-0.13（6）、#26 [KRL]-GPT-0.15（8）、#73 [HL]-GPT-0.13（8）、#110 [MDKJ]-GPT-0.12（4）、#113 [WL]-GPT-0.12-6.1T（1）、#116 [O10]-GPT-0.10（5）。
- CC（5 渠道 / 64 权能）：#67 [BL]-CC-1.1（13）、#68 [HL]-CC-1.1（12）、#72 [HL]-CC-0.9（11）、#106 [MDKJ]-CC-0.9（15）、#114 [O10]-CC-0.9（13）。
- 相对旧基线移除：#108 [BL]-GPT-0.10 的 6 个权能。其余 12 个渠道的名称、状态、优先级、模型列表和权能键与 2026-12-29 09:50 基线一致。
- 未纳入：#99 [HL]-CC-1.4-Reverie（分组 anthropic-reverie，不是 default）、停用的 #111 [WL]-GPT-0.12-6.3A、图像/Gemini/Kimi/MiniMax 等非 GPT/CC 渠道。

新授权名单：`/workspace/ops/channel-weight-only/authorization/20261230-0008+0800-live104-fiberstate55432-drop108-per-model-ability-keys.json`（SHA256 `f2e893641e69a6c3cac6ff6db4895f828312b56dea1824dce0194f05812a2de0`）。

同步只改控制器本地基线、STATE 快照和测试夹具计数，没有在同步步骤写生产，也没有改任何渠道启停状态。写前备份：`/workspace/ops/rb8-v2-20261125/pre-sync-live-20261230-0008/`。GPT/CC 常规上限仍为 50；#26 cap 20 条目保持 enabled=false；#78 cap 0 不变。

同步后单元测试 11/11 通过，隔离 SQL 测试 10/10 通过（12 渠道 / 104 权能），`rb8.py --preflight` 通过：运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261230-001103+0800`，managed 12/104，模拟变更 13 条，未写生产。
