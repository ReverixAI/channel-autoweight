# 主站自动调权每日算法复盘与完善｜2027-01-01

- **复盘时间**：2027-01-01 11:34（北京时间，UTC+8）
- **复盘窗口**：2026-12-31 11:26 至 2027-01-01 11:26（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），当前授权范围 **11 渠道 / 100 abilities**（期间 2026-12-31 18:01 因 `#26 [KRL]-GPT-0.15` 持续故障主动停用 ≥6 小时，范围一度同步为 10 渠道 / 92 abilities；2027-01-01 00:07 停用满 6 小时后恢复 `#26 [KRL]-GPT-0.15`，范围恢复至 11 渠道 / 100 abilities）
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收），未改动授权基线与启停状态，未触碰 `UNCERTAIN.json`（当前无闩锁）
- **提交分支**：`main`（直接推送至 `origin/main`）

---

## 一、过去 24 小时运行盘点与真实异常

### 1. 运行轮次盘点（共 20 次运行目录，不含本次复盘 preflight）
- **成功写入（`mode=apply, state=verified_write`，共 16 轮，0 失败）**：
  - 2026-12-31 11:59 至 17:57（5 轮，11 渠 / 100 键）：全部 `verified_write`，每轮变更 6–9 条 `abilities.weight`，`channels.weight` 变更均为 0。
  - 2026-12-31 19:34 至 2027-01-01 00:03（4 轮，10 渠 / 92 键，`#26 [KRL]-GPT-0.15` 停用期间）：全部 `verified_write`，每轮变更 8–12 条 `abilities.weight`，`channels.weight` 变更均为 0。
  - 2027-01-01 01:33 至 10:29（7 轮，11 渠 / 100 键，`#26 [KRL]-GPT-0.15` 恢复后）：全部 `verified_write`，每轮变更 7–13 条 `abilities.weight`，`channels.weight` 变更均为 0；十轮复盘（第 419–428 轮，`ten-round-review-419-428.md`）核验连续 10 轮合计 94 条 `abilities.weight` 变更、步长均 ≤6，CC 组无变更，回读一致。
- **只读预检（`mode=preflight`，共 4 次）**：
  - 3 次 `preflight_ok`：2026-12-31 11:37（昨日复盘，11/100）、2026-12-31 18:03:50（停用 `#26` 同步，10/92）、2027-01-01 00:08:32（恢复 `#26` 同步，11/100）。
  - 1 次预期护栏拦截（`rb8-20261231-180320+0800`，`stage=prewrite_guard, failure_category=manual_or_config_drift, production_write_attempted=false`）：停用 `#26 [KRL]-GPT-0.15` 同步基线瞬间触发写前漂移护栏并安全中止，30 秒后同步完状态于 `180350` 预检通过。
- **当前闩锁状态**：`/workspace/ops/channel-weight-only/UNCERTAIN.json` **不存在**（无不确定状态闩锁）。

### 2. 过去 24 小时 `gpt-6.2-sol` 渠道性能观察（`newapi` 只读统计，排除测试 token `0,38,1305,1318`）

| 渠道编号与名称 | 总请求 | 成功 | 错误 | 错误率 | TTFT P50 (s) | 端到端耗时 P50 (s) | 端到端平均 TPS (总ct/总耗时) |
|---|---:|---:|---:|---:|---:|---:|---:|
| #2 [SWBS]-GPT-0.16 | 19,238 | 19,233 | 5 | 0.03% | 6.75 | 3.00 | 38.30 |
| #73 [HL]-GPT-0.13 | 15,404 | 15,404 | 0 | 0.00% | 8.49 | 4.00 | 28.70 |
| #23 [BL]-GPT-0.13 | 7,823 | 7,820 | 3 | 0.04% | 7.02 | 3.00 | 35.24 |
| #26 [KRL]-GPT-0.15 | 7,793 | 7,766 | 27 | 0.35% | 5.93 | 6.00 | 23.78 |

> 当前在管全部 11 渠道（已从生产库 `channels` 表核实，均为 `status=1`）：GPT 组 `#2 [SWBS]-GPT-0.16`、`#23 [BL]-GPT-0.13`、`#26 [KRL]-GPT-0.15`、`#73 [HL]-GPT-0.13`、`#113 [WL]-GPT-0.12-6.1T`、`#116 [O10]-GPT-0.10`；CC 组 `#67 [BL]-CC-1.1`、`#68 [HL]-CC-1.1`、`#72 [HL]-CC-0.9`、`#106 [MDKJ]-CC-0.9`、`#114 [O10]-CC-0.9`。
> 观察：`#2 [SWBS]-GPT-0.16` 速率持续领跑（38.30 token/s），`#23 [BL]-GPT-0.13` 次之（35.24 token/s）；`#26 [KRL]-GPT-0.15` 24h 端到端速率仍明显偏低（23.78 token/s，P50 耗时 6.00s），本次 preflight 窗口 GMM-EM 分层显示其 `gpt-6.2-sol` 低质量占比高达 96.4%（超额 +68.4%，z=40.63），自动触发压制 ×0.200。

### 3. 过去 24 小时 `rb8.py` 分类盲区诊断（共 126,275 条在管渠道日志）
- **`type=5` `error_class='unknown'`**：共 **88 条**（占全部 160 条 `type=5` 错误的 55.0%），全部集中在 `#23 [BL]-GPT-0.13`，经逐条核查归为 4 类明确模式：
  1. **上游通用错误码 `upstream_error`（应归 `channel`，48 条）**：`#23 [BL]-GPT-0.13` 在 12-31 15:47–19:16 期间集中返回 `upstream_error`（`gpt-6.3-astra` ×47、`gpt-6.2-sol` ×1）。此前因仅匹配 `upstream failed` / `Upstream request failed` 而漏入 `unknown`，导致该时段 48 次明确上游故障未计入 `channel_fault`。
  2. **上游分组能力缺陷 `当前分组不支持非流式请求`（应归 `channel`，2 条）**：`#23 [BL]-GPT-0.13` `gpt-6.2-sol`（12-31 15:31–15:40）。标准非流式请求被上游分组拒绝，与已有 `channel` 规则 `is not available for this group` 同属上游分组能力缺陷。
  3. **客户端发送不支持的音频模态 `The current upstream does not support audio input for this model.`（应归 `client`，37 条）**：`#23 [BL]-GPT-0.13` `gpt-6.3-astra`（12-31 18:31–19:14），与昨日已归 `client` 的 `Audio input is not supported by this model` / `input_audio is not supported on this conversion route` 完全对等。
  4. **跨账号有状态会话不匹配 `previous_response_id is not available for this user`（应归 `client`，1 条）**：`#23 [BL]-GPT-0.13` `gpt-6.3-astra`（12-31 12:50），与已有 `client` 规则 `Encrypted content item_id did not match` / `Encrypted context cannot be read` 同属多账号中转下的有状态上下文不匹配。
- **`type=2, ct=0` `stream_error_class='unknown'`**：共 **7 条**（全部在 `#23 [BL]-GPT-0.13` `gpt-6.3-astra`，`end_reason='eof'`）：
  5. **上游订阅共享额度耗尽 `The ChatGPT user has reached their Subscription Sharing usage limit`（应归 `channel`，7 条）**：与已有 `channel` 规则 `reached their codex usage limit` 完全对等，属于明确的上游号池额度耗尽故障。
- **长耗时零 token（`type=2, ct=0, use_time>=15, stream_error_class IS NULL`）排查**：除 `client_gone` 外仅有 2 条（`#26 [KRL]-GPT-0.15` `gpt-6.3-astra`，`ss_status='ok', end_reason='eof'`，平均耗时 49s），已由 `rb8.py` 现有 `explicit_empty` / `upstream_empty` 机制覆盖，无新增静默空包盲区。

---

## 二、今日完善内容与验证结果

### 1. 代码与规则改动
1. **`rb8.py`（`export_sql()`）**：
   - `type=5` `channel` 分支新增 3 条规则：`upstream_error`、`当前分组不支持非流式请求`、`reached their Subscription Sharing usage limit`；
   - `type=5` `client` 分支新增 2 条规则：`The current upstream does not support audio input for this model`、`previous_response_id is not available for this user`；
   - `type=2, ct=0` `stream_error_class` 正则同步镜像上述全部 5 条规则，保持 `type=5` 与 `stream_status.end_error` 分类口径一致。
2. **`test_rb8.py`**：
   - 新增 `test_20270101_upstream_error_nonstream_subsharing_channel_and_upstream_audio_prev_resp_client_rules`，覆盖 10 项 SQL 规则存在性断言及端到端归因验证（`#23 [BL]-GPT-0.13` `gpt-6.3-astra` 的 `upstream_error` + `Subscription Sharing usage limit` 以及 `gpt-6.2-sol` 的 `当前分组不支持非流式请求` 均触发 `channel_fault` / `cap30`；`#2 [SWBS]-GPT-0.16` 的音频模态不支持与 `previous_response_id` 不匹配保持 `faults=0, client=2`）。

### 2. 过去 24 小时真实日志回放验证（只读）
- `type=5` `unknown`：**88 → 0（-100.0%）**；其中 `channel` 68 → 118（+50），`client` 4 → 42（+38）。
- `type=2, ct=0` `stream_error_class='unknown'`：**7 → 0（-100.0%）**；其中 `channel` 49 → 56（+7），`client` 0 → 0。
- 合计 `unknown`：**95 → 0（-100.0%）**。

### 3. 全部测试、验收与只读 preflight 结果
- **备份路径**：`/workspace/ops/rb8-v2-20261125/pre-daily-20270101/`
- **`test_rb8.py`**：**14 passed, 0 failed**
- **`test_weight_sql.py`**（隔离本地 PG17，`production_access=false`）：**`ok=true, cases_passed=10`**（11 channels / 100 abilities）
- **`rb8.verify_install()`**：**OK**（8 项资产 SHA256 全部一致）
- **`rb8.py --preflight`**（只读 `check-only`，`applied=false`，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20270101-113253+0800`）：**`state=verified`**（`managed_channels=11`、`managed_abilities=100`、模拟变更 7 条 `abilities.weight`、`channel_changes=0`、`only_ability_weight_changed=true`、`production_write_attempted=false`、`uncertain_latch_set=false`）。
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`7515e97bbb9c552d61b30a40399ef1a7f292a3befbb988a008d9dad011c3ad86`
  - 新 `manifest.json` SHA256：`9dea82230a222725c8d420b540a999c71c32ee744e3d06c8c91bd9e9979efe0d`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20270101-daily-review/` 已归档并镜像到 `/workspace/ops/rb8-v2-20261125/runtime-bundle-current/`（保留全部旧 bundle）。
- **脱敏复盘文档路径**：`/workspace/ops/channel-weight-only/learning/docs/daily-review-20270101.md`（并同步至仓库 `docs/daily-review-20270101.md`）。
