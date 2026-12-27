# 主站自动调权每日算法复盘与完善｜2026-12-27

- **复盘时间**：2026-12-27 11:33（北京时间，UTC+8）
- **复盘窗口**：2026-12-26 11:30 至 2026-12-27 11:30（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），在管范围 **12 渠道 / 102 abilities**（`#26 [KRL]-GPT-0.15` 已由 Groove 于 2026-12-27 02:49 停用并移出范围）
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收）
- **隔离分支**：`rb8/main-v2-20261125`（严禁推送/合并 `main`）

---

## 一、过去 24 小时运行盘点与真实异常

过去 24 小时共记录 13 次运行目录（含 2026-12-26 23:47 升级 `per_channel_model` 后的 9 次正式 `--apply` 均 `verified_write`、3 次 `--preflight` 均 `preflight_ok`，以及升级前 1 次 11:33 `check-only`）。当前无 `UNCERTAIN.json` 闩锁。

通过对过去 24 小时全部 12 个在管渠道的 `newapi` 只读 `logs` 与运行产物核查，发现 **4 项有明确日志证据的真实异常/算法盲区**：

### 1. `type=5` 错误 `unknown` 归类盲区（24h 共 85 条，覆盖 100% 未归类错误）
- **单模型 HTTP 404 路由黑洞盲区（channel_fault 漏检）**：
  - `#72 [HL]-CC-0.9` 在 `claude-haiku-4-5` 上过去 24h **0 次成功、8 次 `type=5` 错误**（其中 7 条为 `Model service returned HTTP 404: The model service could not find the requested resource`），且该键 `abilities` 仍为 `enabled=true, weight=47`。
  - 原 `export_sql()` 未匹配 `Model service returned HTTP 404`，导致这 7 条全部落入 `unknown`，无法计入 `channel_fault` 或触发单模型降权/保护。
- **客户端 4xx / 提示词拦截错误落入 `unknown`（78 条）**：
  - `#117 [O10]-GPT-0.08`（`gpt-6.2-sol`）：37 条 `Invalid prompt: [redacted content]`；`gpt-6.1-sol`：1 条 `Request payload is too large`。
  - `#116 [O10]-GPT-0.10`（`gpt-6.2-sol`）：34 条 `Invalid prompt: [redacted content]`；`gpt-6.1-sol`：3 条 `Request payload is too large`。
  - `#115 [O10]-GPT-0.07-6.3A`（`gpt-6.3-astra`）：1 条 `Request payload is too large`。
  - `#23 [BL]-GPT-0.13`（`gpt-6.3-astra`）：1 条 `Unsupported request content or tool choice.`。
  - `#2 [SWBS]-GPT-0.16`（`gpt-6.3-astra`）：1 条 `：Bad Request`。

### 2. `type=2, completion_tokens=0` 非 `client_gone` 流式错误双向盲区（24h 共 50 条）
- **上游未确认结果中止漏归类为 `unknown`（18 条，应为 `channel_fault`）**：
  - `#117 [O10]-GPT-0.08`（`gpt-6.3-astra`）：14 条 `end_reason=handler_stop` + 2 条 `end_reason=eof`（`pt=0`），`end_error` 为 `Request could not be completed: This request has ended without a confirmed result`。
  - `#2 [SWBS]-GPT-0.16`（`gpt-6.3-astra`）：2 条 `end_reason=done`（`pt>0`），同上报错。
  - 原 `stream_error_class` 未匹配该文案，16 条 `pt=0` 既不计入 `channel_fault` 也不计入 `upstream_empty`。
- **客户端拦截/超长输入流式中止漏归类 + `upstream_empty` 误伤隐患（32 条，应为 `client`）**：
  - `#2 [SWBS]-GPT-0.16`（`gpt-6.1-terra`）：21 条 `handler_stop` `Request blocked.`；`#2 [SWBS]-GPT-0.16`（`gpt-6.3-astra`）：11 条 `handler_stop` `The audio input is too long.`。
  - 且原 `metrics_per_ability()` 计算 `upstream_empty` 时仅排除了 `is_client_disconnect(r)` 与 `toolish`，**未排除 `r['class'] == 'client'`**；一旦客户端拦截行带有 `pt > 0`，会被误判为上游空回复并触发惩罚。

### 3. `independent-review.json` 缺失 `fault_summary`（含 `recent_faults`）可观测性盲区
- 06:01 轮次中 `#2 [SWBS]-GPT-0.16` 的 `gpt-6.2-sol`（49→30）与 `gpt-6.3-astra`（44→30）在 1 小时错误率仅 0.43% / 0.37% 时触发 `channel-fault protection cap30 & no-increase`（因近 10 分钟 `recent_faults >= 2`）；07:34、09:00、10:32 轮次中 `#116 [O10]-GPT-0.10` 与 `#117 [O10]-GPT-0.08` 的 `gpt-6.2-sol` 持续触发故障保护（24h 累计 `Model service temporarily unavailable` 分别 697 条与 694 条）。
- 由于 `independent-review.json` 未单列 `recent_faults` 与故障拆分，多轮报告均无法直接引用近 10 分钟故障计数。

### 4. 观察项（暂不改算法，持续跟踪）
- **`gpt-6.2-sol` 非流式占比高导致单窗 `ttft_n / tps_n` 偏稀疏**：24h 中 `#2 [SWBS]-GPT-0.16`（15910/17712）、`#23 [BL]-GPT-0.13`（7190/7464）、`#73 [HL]-GPT-0.13`（12184/12799）、`#116 [O10]-GPT-0.10`（8737/9596）、`#117 [O10]-GPT-0.08`（8787/9723）均以 `is_stream=false` 为主，单小时内流式样本较少属真实业务形态，当前 `matched_e2e` 与 `tier_quality` 仍正常工作，缺测不补 0 符合规范。
- **`#116 [O10]-GPT-0.10` 与 `#117 [O10]-GPT-0.08` 的 `gpt-6.2-sol` 持续抖动/高故障**：24h 各自累计近 700 条上游暂时不可用，自动保护机制已将其压制在 25 及以下（最新 preflight 进一步降至 19）。
- **`#72 [HL]-CC-0.9` 的 `claude-haiku-4-5`**：今日补齐 HTTP 404 识别后，最新 11:33 preflight 已立即检出 3/3（100%）`channel_fault`；若后续 1 小时窗口达到 `recent_faults >= 2` 将立即触发 cap30 保护，达到 `blackhole_min_n=10` 将触发单模型快速止血。

---

## 二、今日代码完善与测试验收

- **修改前备份**：`/workspace/ops/rb8-v2-20261125/pre-daily-20261227/`
- **核心改动**（`rb8.py`、`test_rb8.py`）：
  1. `export_sql()` `type=5`：`channel` 新增 `Model service returned HTTP 404`；`client` 新增 `Invalid prompt:`、`Request payload is too large`、`Unsupported request content or tool choice`、`Request blocked.`、`The audio input is too long`、`：Bad Request`。
  2. `export_sql()` `type=2, ct=0` `stream_error_class`：`channel` 新增 `request could not be completed|ended without a confirmed result`；`client` 新增 `request blocked\.|the audio input is too long|invalid prompt:|request payload is too large|unsupported request content or tool choice`。
  3. `metrics_per_ability()`：`upstream_empty` 过滤条件补齐 `and r['class'] != 'client'`，杜绝客户端拦截行误触发上游空回复惩罚。
  4. `independent_per_model()`：在 `independent-review.json` 每条键下新增 `fault_summary`（`faults`、`fault_den`、`fault_rate`、`recent_faults`、`client`、`unknown`）。
  5. `test_rb8.py`：新增 `test_20261227_error_classification_and_upstream_empty_client_exclusion` 回归测试。
- **测试与验收结果**：
  - `test_rb8.py`：**9 passed, 0 failed**
  - `test_weight_sql.py`（本地隔离 PG17，`production_access=false`）：**ok=true, 10 cases passed**（12 channels / 102 abilities）
  - `rb8.verify_install()`：**OK**
  - `rb8.py --preflight`（只读，`applied=false`）：**verified / preflight_ok**（运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261227-113332+0800`，实时检出 `#72 [HL]-CC-0.9` `claude-haiku-4-5` 3/3 `channel_fault` 并正确输出 `fault_summary`）
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`1c9083c7d29a227fc94299ee3877d39a10d6ee5ba70927f3126a63fb50a98a9c`
  - 新 `manifest.json` SHA256：`e740eebfc4feadaa637a7c6f1f5c4dbbf843d33a9711af52e4d56ea2309fb748`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20261227-daily-review/` 已归档并镜像到 `runtime-bundle-current/`（保留全部旧 bundle）。
- **Mac 归档状态**：MacBook Pro 当前离线，本脱敏复盘留存在云电脑 `/workspace/ops/channel-weight-only/learning/docs/daily-review-20261227.md` 及仓库 `docs/daily-review-20261227.md`，待 Mac 在线后可同步至 `~/grokbot/ReverixAI/运维/主站权重/算法经验本/`。
