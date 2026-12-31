# 主站自动调权每日算法复盘与完善｜2026-12-31

- **复盘时间**：2026-12-31 11:38（北京时间，UTC+8）
- **复盘窗口**：2026-12-30 11:30 至 2026-12-31 11:30（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），当前授权范围 **11 渠道 / 100 abilities**（2026-12-30 15:54 恢复 `#26 [KRL]-GPT-0.15` 纳入范围，从 10 渠道 / 92 abilities 恢复至 11 渠道 / 100 abilities）
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收），未改动授权基线与启停状态，未触碰 `UNCERTAIN.json`（当前无闩锁）
- **提交分支**：`main`（直接推送至 `origin/main`）

---

## 一、过去 24 小时运行盘点与真实异常

### 1. 运行轮次盘点（共 18 次运行目录，不含本次复盘 preflight）
- **成功写入（`mode=apply, state=verified_write`，共 16 轮，0 失败）**：
  - 2026-12-30 12:07、13:33、14:58（3 轮，10 渠 / 92 键）：全部 `verified_write`，每轮变更 8–9 条 `abilities.weight`，`channels.weight` 变更均为 0。
  - 2026-12-30 16:35 至 2026-12-31 10:37（13 轮，11 渠 / 100 键，`#26 [KRL]-GPT-0.15` 恢复后）：全部 `verified_write`，每轮变更 3–11 条 `abilities.weight`，`channels.weight` 变更均为 0，CC 模型无权重变更，十轮复盘（第 399–408 轮，`ten-round-review-399-408.md`）回读核验 100/100 一致。
- **只读预检（`mode=preflight, state=preflight_ok`，共 2 次）**：2026-12-30 11:41（昨日复盘，10 渠 / 92 键）、2026-12-30 15:54（`#26 [KRL]-GPT-0.15` 恢复同步，11 渠 / 100 键），均通过且无生产写入。
- **写前护栏 / 导出失败**：**0 次**（过去 24 小时全链路零失败）。
- **当前闩锁状态**：`/workspace/ops/channel-weight-only/UNCERTAIN.json` **不存在**（无不确定状态闩锁）。

### 2. 过去 24 小时 `gpt-6.2-sol` 渠道性能观察（`newapi` 只读统计，排除测试 token）

| 渠道编号与名称 | 总请求 | 成功 | 错误 | 错误率 | TTFT P50 (s) | 端到端耗时 P50 (s) | 端到端平均 TPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| #2 [SWBS]-GPT-0.16 | 11,822 | 11,804 | 18 | 0.15% | 6.10 | 3.00 | 41.21 |
| #73 [HL]-GPT-0.13 | 10,231 | 10,231 | 0 | 0.00% | 8.70 | 4.00 | 32.90 |
| #23 [BL]-GPT-0.13 | 5,669 | 5,669 | 0 | 0.00% | 6.35 | 6.00 | 33.86 |
| #26 [KRL]-GPT-0.15 | 5,325 | 5,281 | 44 | 0.83% | 6.75 | 6.00 | 24.48 |

> 当前在管全部 11 渠道（已从生产库核实）：GPT 组 `#2 [SWBS]-GPT-0.16`、`#23 [BL]-GPT-0.13`、`#26 [KRL]-GPT-0.15`、`#73 [HL]-GPT-0.13`、`#113 [WL]-GPT-0.12-6.1T`、`#116 [O10]-GPT-0.10`；CC 组 `#67 [BL]-CC-1.1`、`#68 [HL]-CC-1.1`、`#72 [HL]-CC-0.9`、`#106 [MDKJ]-CC-0.9`、`#114 [O10]-CC-0.9`。
> 观察：`#2 [SWBS]-GPT-0.16` 速度持续领跑（41.21 token/s）；`#26 [KRL]-GPT-0.15` 于 2026-12-30 15:54 恢复后，在 12-31 00:00–03:59 出现一波集中波动（03:00 时段 19 次渠道错误，`gpt-6.2-sol` 权重被保护性压至 cap30 区间），04:00 后显著收敛（10:00 时段 1,184/1,184 零错），但整体 24h TPS（24.48 token/s）仍明显低于同池其余 3 个渠道。

### 3. 过去 24 小时 `rb8.py` 分类盲区诊断（共 108,083 条在管渠道日志）
- **`type=2, ct=0` `stream_error_class='unknown'`**：**0 条**（昨日 `b35de51` 补齐空 `end_error` 静默 EOF 规则后，过去 24 小时 62 条非 `client_gone` 流错误全部精准归类：`channel=50`、`client=12`、`unknown=0`；其中 `#26 [KRL]-GPT-0.15` `gpt-6.3-astra` 的 4 条静默 `eof` 空 `end_error` 全部被捕获为 `channel`）。
- **`type=5` `error_class='unknown'`**：共 **31 条**，经逐条核查全部属于 7 类明确模式：
  1. **上游模型不可用（应归 `channel`，5 条）**：`#26 [KRL]-GPT-0.15` `gpt-6.1-terra` 返回 `model gpt-6.1-terra is unavailable`（5 条，12-31 01:09–01:21）。渠道声明支持该模型却报不可用，属于明确上游故障，此前因未匹配 `temporarily unavailable` 而漏入 `unknown`。
  2. **客户端发送不支持的音频输入（应归 `client`，13 条）**：`Audio input is not supported by this model.`（12 条：`#2 [SWBS]-GPT-0.16` `gpt-6.1-terra` ×9、`#26 [KRL]-GPT-0.15` `gpt-6.1-terra`/`gpt-6.1-sol`/`codex-auto-review` ×3）及 `input_audio is not supported on this conversion route`（1 条：`#23 [BL]-GPT-0.13` `gpt-6.1-sol`）。
  3. **Anthropic 客户端工具链消息格式错（应归 `client`，5 条）**：`` `tool_use` ids were found without `tool_result` blocks immediately after ``（`#114 [O10]-CC-0.9` `claude-sonnet-5` ×3、`#106 [MDKJ]-CC-0.9` `claude-sonnet-5` ×2），与已归 `client` 的 OpenAI `No tool call found for function call output` 完全对等。
  4. **Codex 不支持的内容模态（应归 `client`，4 条）**：`User codex supports text, image, and file input. Remove unsupported content or use an API key instead.`（`#73 [HL]-GPT-0.13` `gpt-6.3-astra` ×4，12-30 18:53–19:01）。
  5. **Responses API 参数非法（应归 `client`，3 条）**：`Invalid response.create payload: Invalid 'max_output_tokens': integer below minimum value. Expected a value >= 16`（`#73 [HL]-GPT-0.13` `gpt-6.3-astra` ×3）。
  6. **内容风控拦截（应归 `client`，1 条）**：`This content was flagged for possible biological risk.`（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra` ×1），与已有 `flagged for possible cybersecurity risk` 同属安全风控拒绝。

---

## 二、今日完善内容与验证结果

### 1. 代码与规则改动
1. **`rb8.py`（`export_sql()`）**：
   - `type=5` `channel` 分支新增：`content ~* 'model [^[:space:]]+ is unavailable'`；
   - `type=5` `client` 分支新增 6 条规则：`Audio input is not supported by this model`、`input_audio is not supported on this conversion route`、`` `tool_use` ids were found without `tool_result` blocks immediately after ``、`User codex supports text, image, and file input`、`Invalid response.create payload:`、`flagged for possible biological risk`；
   - `type=2, ct=0` `stream_error_class` 正则同步镜像上述 7 条规则，保持 `type=5` 与 `stream_status.end_error` 分类口径一致。
2. **`test_rb8.py`**：
   - 新增 `test_20261231_model_unavailable_channel_and_audio_tool_use_codex_bio_client_rules`，覆盖 SQL 规则存在性及端到端归因验证（`#26 [KRL]-GPT-0.15` `gpt-6.1-terra` 不可用触发 `channel_fault` / `cap30`，`#2 [SWBS]-GPT-0.16` / `#73 [HL]-GPT-0.13` / `#114 [O10]-CC-0.9` 客户端错误保持 `faults=0`）。

### 2. 过去 24 小时真实日志回放验证（只读）
- `type=5` `unknown`：**31 → 0（-100.0%）**；其中 `channel` 131 → 136（+5），`client` 5 → 31（+26）。
- `type=2, ct=0` `stream_error_class='unknown'`：**0 → 0**（`channel=50`、`client=12`）。

### 3. 全部测试、验收与只读 preflight 结果
- **备份路径**：`/workspace/ops/rb8-v2-20261125/pre-daily-20261231/`
- **`test_rb8.py`**：**13 passed, 0 failed**
- **`test_weight_sql.py`**（隔离本地 PG17，`production_access=false`）：**`ok=true, cases_passed=10`**（11 channels / 100 abilities）
- **`rb8.verify_install()`**：**OK**（8 项资产 SHA256 全部一致）
- **`rb8.py --preflight`**（只读 `check-only`，`applied=false`，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261231-113737+0800`）：**`state=verified`**（`managed_channels=11`、`managed_abilities=100`、导出 `row_count=4911`、模拟变更 8 条 `abilities.weight`、`channel_changes=0`、`only_ability_weight_changed=true`、`production_write_attempted=false`、`uncertain_latch_set=false`）。
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`4a4a2453635afa3ce4020aa59aa99cac8504b0ea718bd2cbb86da85b58149d72`
  - 新 `manifest.json` SHA256：`e3d9715cc38d9487f67121f3efb46f58cd22d30fba911662ef7e5555a7a51c29`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20261231-daily-review/` 已归档并镜像到 `/workspace/ops/rb8-v2-20261125/runtime-bundle-current/`（保留全部旧 bundle）。
- **脱敏复盘文档路径**：`/workspace/ops/channel-weight-only/learning/docs/daily-review-20261231.md`（并同步至仓库 `docs/daily-review-20261231.md`）。
