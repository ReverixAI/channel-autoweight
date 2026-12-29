# 主站自动调权每日算法复盘与完善｜2026-12-29

- **复盘时间**：2026-12-29 11:34（北京时间，UTC+8）
- **复盘窗口**：2026-12-28 11:30 至 2026-12-29 11:30（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），当前授权范围 **13 渠道 / 110 abilities**（2026-12-29 09:50 `pt135u` 已同步至线上启用 default 组 GPT/CC 渠道）
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收），未改动授权基线，未触碰 `UNCERTAIN.json`（当前无闩锁）
- **提交分支**：`main`（直接推送至 `origin/main`）

---

## 一、过去 24 小时运行盘点与真实异常

### 1. 运行轮次盘点（共 19 次运行目录）
- **2026-12-28 11:34 至 2026-12-29 08:57（16 轮：1 次昨日 preflight + 15 次定时 apply）**：均在写前护栏安全停止（`stage=prewrite_guard`，`failure_category=scope_cardinality_drift`，`production_write_attempted=false`，`uncertain_latch_set=false`），因当时控制器基线仍为旧 12 渠道 / 102 abilities，与线上增减后的渠道集合不一致。
- **2026-12-29 09:50（`pt135u` / commit `14e6693`）**：应 Groove 要求将控制器基线同步至当前启用的 default 组 GPT/CC 渠道（**13 渠道 / 110 abilities**）：
  - **GPT（8 渠道 / 46 abilities）**：`#2 [SWBS]-GPT-0.16`、`#23 [BL]-GPT-0.13`、`#26 [KRL]-GPT-0.15`、`#73 [HL]-GPT-0.13`、`#108 [BL]-GPT-0.10`、`#110 [MDKJ]-GPT-0.12`、`#113 [WL]-GPT-0.12-6.1T`、`#116 [O10]-GPT-0.10`。
  - **CC（5 渠道 / 64 abilities）**：`#67 [BL]-CC-1.1`、`#68 [HL]-CC-1.1`、`#72 [HL]-CC-0.9`、`#106 [MDKJ]-CC-0.9`、`#114 [O10]-CC-0.9`。
- **2026-12-29 09:52、10:34（恢复运行 3 轮）**：
  - `rb8-20261229-095212+0800`（`preflight` → `preflight_ok`）；
  - `rb8-20261229-095217+0800`（`apply` → `verified_write`，变更 9 条 `abilities.weight`）；
  - `rb8-20261229-103454+0800`（`apply` → `verified_write`，变更 13 条 `abilities.weight`，`gpt-6.3-astra` 出现 `#26 [KRL]-GPT-0.15` `unknown=1`、`#73 [HL]-GPT-0.13` `unknown=2`）。

### 2. `type=2, completion_tokens=0` 流式错误 `unknown` 归类盲区（过去 24h 共 60 条，覆盖 13 渠道 121,718 条日志）
- **客户端大音频负载漏归类为 `unknown`（51 条，占 85.0%，应为 `client`）**：
  - `The combined audio input is too large.`：**51 条**（`#2 [SWBS]-GPT-0.16` `gpt-6.3-astra`，50 条 `handler_stop` + 1 条 `eof`，平均耗时 21.2s）。原规则仅匹配 `The audio input is too long`，漏掉了合并音频超限文案。
- **上游长耗时失败漏归类为 `unknown`（3 条，应为 `channel`）**：
  - `upstream failed`：**3 条**（`#23 [BL]-GPT-0.13` `gpt-6.3-astra`，`handler_stop`，平均耗时 **181.0s**、最大 **181s**）。原规则仅匹配 `upstream request failed`，漏掉了简短的 `upstream failed`，导致 3 分钟黑洞式挂起未计入 `channel_fault`。
- **客户端加密推理上下文失效漏归类为 `unknown`（2 条，应为 `client`）**：
  - `Encrypted content could not be decrypted or parsed`：**2 条**（`#73 [HL]-GPT-0.13` `gpt-6.3-astra`，`eof`，2~5s），与昨日已归类为 `client` 的 `Encrypted context cannot be read` 同属客户端加密上下文无法解密问题。
- **刻意保留 `unknown` 不盲目归类（4 条）**：
  - `decode responses Lite request body: EOF`：**2 条**（`#2 [SWBS]-GPT-0.16` `gpt-6.3-astra`，20s），可能为客户端上传中断或网关 EOF，语义有歧义，保持 `unknown`；
  - `end_reason=eof` 且 `end_error=''`、`pt>0`：**2 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`，均值 58.0s），已由 `metrics_per_ability()` 计入 `upstream_empty`，无需重复归类。

### 3. `type=5` 错误 `unknown` 归类盲区（过去 24h 共 16 条）
- **上游故障漏归类为 `unknown`（2 条，应为 `channel`）**：
  - `Request could not be completed` / `ended without a confirmed result`：**1 条**（`#26 [KRL]-GPT-0.15` `gpt-6.1-sol`）。该模式已于 2026-12-27 加入 `stream_error_class`，但漏加入 `type=5 error_class`，本次补齐对称性。
  - `upstream produced no response`：**1 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`）。
- **客户端 4xx / 参数错误漏归类为 `unknown`（5 条，应为 `client`）**：
  - `This conversation is too large to send in one request`：**2 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`，附图导致单次请求超限）；
  - `The following tools cannot be used with reasoning.effort`：**1 条**（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`，`web_search` 与 `minimal` 不兼容）；
  - `"thinking.type.disabled" is not supported for this model`：**1 条**（`#114 [O10]-CC-0.9` `claude-opus-5-6`，与 `Adaptive thinking required` 同类）；
  - `Upstream encrypted content error`：**1 条**（`#2 [SWBS]-GPT-0.16` `gpt-6.2-sol`，HTTP `status_code=400`，与加密上下文无法解密同类）。
- **核实后刻意保留 `unknown`（9 条，均含 HTTP `status_code=400`）**：
  - `请求被拒绝`：**6 条**（`#73 [HL]-GPT-0.13` `gpt-6.3-astra`，`status_code=400`，`use_time` 379~1144s），存在上游风控/长请求拦截歧义，暂不强行归类，持续观察；
  - `openai_error`：**3 条**（`#2 [SWBS]-GPT-0.16` `gpt-6.3-astra`，`status_code=400`），无具体错误描述，保持 `unknown` 避免误判。

### 4. 过去 24h `gpt-6.2-sol` 流式端到端速率（`ct>=50, use_time>=3, is_stream IS NOT FALSE`）
- `#23 [BL]-GPT-0.13`：**33.61 tok/s**（n=955，e2e p50=12.0s）
- `#2 [SWBS]-GPT-0.16`：**32.26 tok/s**（n=1,847，e2e p50=9.0s）
- `#26 [KRL]-GPT-0.15`：**30.14 tok/s**（n=794，e2e p50=9.5s）
- `#108 [BL]-GPT-0.10`：**28.33 tok/s**（n=801，e2e p50=7.0s）
- `#110 [MDKJ]-GPT-0.12`：**28.16 tok/s**（n=1,462，e2e p50=11.0s）
- `#73 [HL]-GPT-0.13`：**27.52 tok/s**（n=2,244，e2e p50=9.0s；近 1h 11:33 preflight 降至 21.76 tok/s、TTFT p50 升至 17.62s，GMM 低质量占比达 34.1%，权重模拟 33→27，机制工作正常）

---

## 二、今日代码完善与测试验收

- **修改前备份**：`/workspace/ops/rb8-v2-20261125/pre-daily-20261229/`
- **核心改动**（`rb8.py`、`test_rb8.py`）：
  1. `export_sql()` `type=5`：`channel` 新增 `Request could not be completed`、`ended without a confirmed result`、`upstream produced no response`、`upstream failed`；`client` 新增 `The combined audio input is too large`、`This conversation is too large to send in one request`、`The following tools cannot be used with reasoning.effort`、`"thinking.type.disabled" is not supported for this model`、`Encrypted content could not be decrypted or parsed`、`Upstream encrypted content error`。
  2. `export_sql()` `type=2, ct=0` `stream_error_class`：`channel` 正则新增 `upstream produced no response|upstream failed`；`client` 正则同步补齐上述 6 条客户端规则。在过去 24h 真实数据上，将 `stream_error_class='unknown'` 从 **60 条降至 4 条**（降幅 93.3%），将 `type=5 unknown` 从 **16 条降至 9 条**（降幅 43.8%）。
  3. `test_rb8.py`：新增 `test_20261229_upstream_failed_no_response_and_audio_encrypted_client_rules` 回归测试。
- **测试与验收结果**：
  - `test_rb8.py`：**11 passed, 0 failed**
  - `test_weight_sql.py`（本地隔离 PG17，`production_access=false`）：**ok=true, 10 cases passed**（13 channels / 110 abilities）
  - `rb8.verify_install()`：**OK**（8 项资产哈希全部一致）
  - `rb8.py --preflight`（只读 `check-only`，`applied=false`，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261229-113321+0800`）：**`state=verified`**（`managed_channels=13`、`managed_abilities=110`、导出 `row_count=6771`、模拟变更 18 条 `abilities.weight`、`production_write_attempted=false`、`uncertain_latch_set=false`）。
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`8389970a83c665d5afb76b70d0e550ee08f7ed246b94cb936332bc533b7d51b5`
  - 新 `manifest.json` SHA256：`ee2ce58b09d9dda9f598f8994c2239c6735216dc33c1a04b00c80b5fb9061557`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20261229-daily-review/` 已归档并镜像到 `runtime-bundle-current/`（保留全部旧 bundle）。
- **脱敏复盘文档路径**：`/workspace/ops/channel-weight-only/learning/docs/daily-review-20261229.md`（并同步至仓库 `docs/daily-review-20261229.md`）。
