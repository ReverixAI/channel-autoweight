# 主站自动调权每日算法复盘与完善｜2026-12-28

- **复盘时间**：2026-12-28 11:34（北京时间，UTC+8）
- **复盘窗口**：2026-12-27 11:30 至 2026-12-28 11:30（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），当前授权范围 **12 渠道 / 102 abilities**
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收），未改动授权基线，未触碰 `UNCERTAIN.json`（当前无闩锁）
- **提交分支**：`main`（直接推送至 `origin/main`）

---

## 一、过去 24 小时运行盘点与真实异常

### 1. 运行轮次盘点（共 17 次运行目录）
- **2026-12-27 11:33**：`rb8-20261227-113332+0800`（`preflight` → `preflight_ok`，昨日每日复盘验收）
- **2026-12-27 11:59、13:27**：`rb8-20261227-115901+0800`、`rb8-20261227-132750+0800`（`apply` → `verified_write`；`STATE.json` 仍指向 13:27 成功轮，经验账本停在 ordinal 383）
- **2026-12-27 15:02 至 2026-12-28 10:29（连续 14 轮）**：均在写前护栏安全停止（`stage=prewrite_guard`，`failure_category=scope_cardinality_drift`，`production_write_attempted=false`，`uncertain_latch_set=false`）：
  - 期望 12 渠道 / 102 abilities，线上观测 10 渠道 / 92 abilities（移除 11 条、新增 1 条）：
    - 移除：`#72 [HL]-CC-0.9`（`claude-haiku-4-5`）、`#115 [O10]-GPT-0.07-6.3A`（渠道已删，`gpt-6.3-astra`）、`#116 [O10]-GPT-0.10`（`gpt-6.2-sol`、`gpt-6.3-astra`）、`#117 [O10]-GPT-0.08`（渠道已删，7 条权能）；
    - 新增：`#73 [HL]-GPT-0.13`（`gpt-6.3-astra`）。
  - 此外线上活跃（`status=1`）但不在当前 102 键基线内的 GPT 渠道包括 `#26 [KRL]-GPT-0.15`、`#110 [MDKJ]-GPT-0.12`、`#112 [WL]-GPT-0.115-6.3A`。待 Groove 确认后再同步基线，本轮严格不改基线。

### 2. `type=5` 错误 `unknown` 归类盲区（过去 24h 共 67 条，覆盖 GPT/CC 渠道 100% 剩余未归类错误）
- **上游故障漏归类为 `unknown`（53 条，应为 `channel`）**：
  - `stream error: stream ID <N>; INTERNAL_ERROR; received from peer`（HTTP/2 对端 RST_STREAM 内部错误）：**49 条**（`#26 [KRL]-GPT-0.15` `gpt-6.2-sol` 48 条、`gpt-6.3-astra` 1 条）。
  - `The response stream ended unexpectedly. Please try again.`：**4 条**（`#26 [KRL]-GPT-0.15` `gpt-6.2-sol`）。
- **客户端 4xx / 参数错误漏归类为 `unknown`（14 条，应为 `client`）**：
  - `each thinking block must contain thinking`：**8 条**（`#114 [O10]-CC-0.9` `claude-opus-5-6` 7 条、`#106 [MDKJ]-CC-0.9` `claude-opus-5-6` 1 条；直接解释了昨日 13:27 轮次报告中 `#114 [O10]-CC-0.9` 出现的 `unknown=1`）。
  - `prompt is too long:`：**2 条**（`#68 [HL]-CC-1.1` `claude-opus-5-5`，`1000052 tokens > 1000000 maximum`）。
  - `array_above_max_length`：**1 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`）。
  - `Encrypted context cannot be read`：**1 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`）。
  - `Invalid JSON Schema in output format`：**1 条**（`#106 [MDKJ]-CC-0.9` `claude-haiku-5-5`）。
  - `does not support assistant message prefill`：**1 条**（`#114 [O10]-CC-0.9` `claude-opus-5-6`）。

### 3. `type=2, completion_tokens=0` 非 `client_gone` 流式错误 `unknown` 归类盲区（过去 24h GPT/CC 10 条 + 网关通用超时 2 条）
- `The response stream ended unexpectedly`：**5 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra` 4 条、`gpt-6.2-sol` 1 条，含 63s 长耗时零 token），应归为 `channel`。
- `The ChatGPT user has reached their codex usage limit`（上游订阅账号额度耗尽）：**2 条**（`#116 [O10]-GPT-0.10` `gpt-6.3-astra`，`end_reason=eof, pt=0`），应归为 `channel`。
- `等待首个输出超时`（网关通用首字超时提示）：在 `#71 [HL]-Gemini-0.48` 上观测到 **2 条**（91s / 106s），属全站通用上游超时文案，同步补入 `channel` 规则以防 GPT/CC 漏判。
- `end_error=''` 且 `stream_status.status='error', end_reason='eof'`（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra` **3 条**，均 `pt>0`、均值 49.0s）：已由 `upstream_empty` 计入空回复惩罚，保持 `unknown` 不盲目归类，避免无文本误伤。

### 4. 24h `gpt-6.2-sol` 流式端到端速率与观察项（暂不改算法，持续跟踪）
- **过去 24h `gpt-6.2-sol` 流式平均端到端 TPS（`ct>=50, use_time>=3, is_stream IS NOT FALSE`）**：
  - `#2 [SWBS]-GPT-0.16`：**37.53 tok/s**（n=2,080）
  - `#116 [O10]-GPT-0.10`：**33.40 tok/s**（n=16，移除模型前）
  - `#23 [BL]-GPT-0.13`：**30.21 tok/s**（n=925）
  - `#110 [MDKJ]-GPT-0.12`：**29.86 tok/s**（n=1,124；暂未纳管）
  - `#117 [O10]-GPT-0.08`：**28.74 tok/s**（n=144，删除渠道前）
  - `#73 [HL]-GPT-0.13`：**28.16 tok/s**（n=1,926）
  - `#26 [KRL]-GPT-0.15`：**27.95 tok/s**（n=822；暂未纳管）
- **未纳管渠道异常观察**：`#110 [MDKJ]-GPT-0.12` 过去 24h 累计 `type=5` 错误 **672 条**（相对 10,657 次成功约 5.9%）及 5 条均值 196.2s 的零 token `handler_stop` 错误，若后续纳入自动调权范围需重点关注其故障保护表现。
- **长耗时 `st_status=ok, ct=0, pt=0` 观察**：`#73 [HL]-GPT-0.13`（6 条，均值 49.0s）与 `#23 [BL]-GPT-0.13`（3 条，均值 70.3s）在 `gpt-6.3-astra` 的 `openai_responses` 路由上出现超大请求体（最高 ~10MB）零 token 完成记录，持续跟踪。

---

## 二、今日代码完善与测试验收

- **修改前备份**：`/workspace/ops/rb8-v2-20261125/pre-daily-20261228/`
- **核心改动**（`rb8.py`、`test_rb8.py`）：
  1. `export_sql()` `type=5`：`channel` 新增 `(stream error: AND INTERNAL_ERROR)`、`The response stream ended unexpectedly`、`reached their codex usage limit`、`等待首个输出超时`；`client` 新增 `each thinking block must contain thinking`、`prompt is too long:`、`array_above_max_length`、`Encrypted context cannot be read`、`Invalid JSON Schema in output format`、`does not support assistant message prefill`。
  2. `export_sql()` `type=2, ct=0` `stream_error_class`：`channel` 正则新增 `the response stream ended unexpectedly|reached their codex usage limit|等待首个输出超时|stream error:.*internal_error`；`client` 正则同步补齐上述 6 条客户端规则，确保流式拦截场景下同时排除出 `upstream_empty`。
  3. `test_rb8.py`：新增 `test_20261228_h2_internal_error_stream_ended_usage_limit_and_client_rules` 回归测试。
- **测试与验收结果**：
  - `test_rb8.py`：**10 passed, 0 failed**
  - `test_weight_sql.py`（本地隔离 PG17，`production_access=false`）：**ok=true, 10 cases passed**（12 channels / 102 abilities）
  - `rb8.verify_install()`：**OK**（8 项资产哈希全部一致）
  - `rb8.py --preflight`（只读，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261228-113400+0800`）：新 `export_sql()` 在生产 `newapi` 只读事务中执行成功（导出 `row_count=4089`），随后按预期在 `prewrite_guard` 停止（`scope_cardinality_drift`，期望 12/102 vs 观测 10/92，`production_write_attempted=false`，`uncertain_latch_set=false`）。
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`e740eebfc4feadaa637a7c6f1f5c4dbbf843d33a9711af52e4d56ea2309fb748`
  - 新 `manifest.json` SHA256：`b0dae555823fd58c237aaddf9724e64ae1502f9200475b7a32db1a5c44c6962a`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20261228-daily-review/` 已归档并镜像到 `runtime-bundle-current/`（保留全部旧 bundle）。
- **脱敏复盘文档云电脑路径**：`/workspace/ops/channel-weight-only/learning/docs/daily-review-20261228.md`（并同步至仓库 `docs/daily-review-20261228.md`），待由父 Bot 归档至 Mac `~/grokbot/ReverixAI/运维/主站权重/算法经验本/`。
