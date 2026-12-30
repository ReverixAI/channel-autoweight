# 主站自动调权每日算法复盘与完善｜2026-12-30

- **复盘时间**：2026-12-30 11:42（北京时间，UTC+8）
- **复盘窗口**：2026-12-29 11:30 至 2026-12-30 11:35（北京时间，过去 24 小时）
- **当前控制器基线**：`rb8.py`（Schema v2，`per_channel_model`，仅写 `abilities.weight`，不改 `channels.weight`），当前授权范围 **10 渠道 / 92 abilities**（2026-12-30 09:45 `pt138u` 移出已删除 `#110 [MDKJ]-GPT-0.12` 与已禁用 `#26 [KRL]-GPT-0.15`）
- **生产写入**：本次复盘**未执行**任何生产写入（仅只读 `REPEATABLE READ READ ONLY` 诊断与 `rb8.py --preflight` 验收），未改动授权基线，未触碰 `UNCERTAIN.json`（当前无闩锁）
- **提交分支**：`main`（直接推送至 `origin/main`）

---

## 一、过去 24 小时运行盘点与真实异常

### 1. 运行轮次盘点（共 22 次运行目录，不含本次复盘 preflight）
- **成功写入（`mode=apply, state=verified_write`，共 11 轮）**：
  - 2026-12-29 12:07 至 22:33（8 轮，13 渠 / 110 键）：全部 `verified_write`，每轮仅变更 10–20 条 `abilities.weight`，`channels.weight` 变更均为 0。
  - 2026-12-30 00:11（1 轮，12 渠 / 104 键）：`#108 [BL]-GPT-0.10` 禁用并同步范围后恢复，`verified_write`（13 条 `abilities.weight` 变更）。
  - 2026-12-30 09:46、10:35（2 轮，10 渠 / 92 键）：`pt138u` 移出已删除 `#110 [MDKJ]-GPT-0.12` 与禁用 `#26 [KRL]-GPT-0.15` 后恢复，均 `verified_write`（各 6 条 `abilities.weight` 变更）。
- **只读预检（`mode=preflight, state=preflight_ok`，共 4 次）**：2026-12-29 11:33（昨日复盘）、2026-12-30 00:11（12/104 同步）、2026-12-30 09:46（×2，10/92 同步），全部通过且无生产写入。
- **写前护栏与只读导出拦截（`state=failed`，共 7 次，全部 `production_write_attempted=false, uncertain_latch_set=false`）**：
  - `rb8-20261229-235844+0800`：`stage=prewrite_guard, failure_category=manual_or_config_drift`（`#108 [BL]-GPT-0.10` 状态变更为禁用）。
  - `rb8-20261230-013702+0800`、`042944`、`060103`、`073133`、`085945`（5 轮）：`stage=prewrite_guard, failure_category=scope_cardinality_drift`（期望 12 渠 / 104 键，线上观察 11 渠 / 100 键，因 `#110 [MDKJ]-GPT-0.12` 及其 4 条 abilities 被删除）。
  - `rb8-20261230-025938+0800`（1 轮）：`stage=readonly_export, failure_category=ssh_transport_failed`（15 秒连接超时，安全终止无写入）。
- **当前闩锁状态**：`/workspace/ops/channel-weight-only/UNCERTAIN.json` **不存在**（无不确定状态闩锁）。

### 2. 过去 24 小时 `gpt-6.2-sol` 渠道性能观察（`newapi` 只读统计，排除测试 token）

| 渠道编号与名称 | 总请求 | 成功 | 错误 | 错误率 | TTFT P50 (s) | 端到端耗时 P50 (s) | 端到端平均 TPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| #2 [SWBS]-GPT-0.16 | 8,659 | 8,656 | 3 | 0.03% | 7.35 | 5.00 | 38.57 |
| #26 [KRL]-GPT-0.15（已禁用） | 5,285 | 5,227 | 58 | 1.10% | 7.84 | 6.00 | 26.93 |
| #73 [HL]-GPT-0.13 | 4,995 | 4,995 | 0 | 0.00% | 9.76 | 4.00 | 28.16 |
| #108 [BL]-GPT-0.10（已禁用） | 4,571 | 4,570 | 1 | 0.02% | 5.66 | 5.00 | 31.92 |
| #110 [MDKJ]-GPT-0.12（已删除） | 3,840 | 3,466 | 374 | 9.74% | 7.63 | 6.00 | 34.42 |
| #23 [BL]-GPT-0.13 | 3,262 | 3,262 | 0 | 0.00% | 6.91 | 5.00 | 29.71 |

- 观察：在当前保留的 3 条 `gpt-6.2-sol` 渠道中，`#2 [SWBS]-GPT-0.16` 端到端 TPS（38.57）最高且错误率仅 0.03%；`#23 [BL]-GPT-0.13` 与 `#73 [HL]-GPT-0.13` 过去 24h `type=5` 错误均为 0，但 `#73 [HL]-GPT-0.13` TTFT P50（9.76s）偏高，最新 preflight（11:41）显示 `#23 [BL]-GPT-0.13` 近 1h 出现动态低质量占比偏高（47.5%，z=22.09）而触发动态压制；已删除的 `#110 [MDKJ]-GPT-0.12` 24h 错误率高达 9.74%（374/3,840），禁用 `#26 [KRL]-GPT-0.15` 亦伴随大量流中断与空回复。

### 3. 过去 24 小时新发现的分类与长耗时零 Token 盲区（`newapi` 只读诊断）
过去 24h 纳管及近期移出渠道共产生 `type=2` 日志 **121,274** 条（其中 `ct=0` 1,696 条、`ct=0 且 use_time≥30s` 397 条）、`type=5` 错误 **717** 条（改进前 `channel=676 / client=31 / unknown=10`）：

1. **严重盲区：`type=2, ct=0, stream_status.status='error', end_reason='eof'` 且 `end_error` 为空（10 条，全部 `use_time=46–104s`）**：
   - 全部出现在 `#26 [KRL]-GPT-0.15` 的 `gpt-6.3-astra`（2026-12-29 14:45 1 条 + 2026-12-30 06:07–06:27 9 条），`prompt_tokens=11,241–134,778`、`completion_tokens=0`、`content_chunks=0`，且 **`content_timing_measured=false`**。
   - 原逻辑中因 `end_error` 为空导致 `stream_error_class='unknown'`，随后 `classify()` 的 `explicit_empty` 分支又因 `timing_measured=false` 未命中，最终全部漏入 `class='unknown'`，既未计入 `channel_fault` 也未计入 `explicit_empty`，完全绕过了故障率与 `recent_faults` 护栏。
2. **`type=5` `unknown` 客户端参数/合规拒答盲区（10 条中 9 条可明确归类为 `client`）**：
   - `does not support thinking.budget_tokens; omit it`（**8 条**：`#67 [BL]-CC-1.1` × 5、`#106 [MDKJ]-CC-0.9` × 3，模型 `claude-sonnet-5-6`）→ 客户端传参错误（`client`）。
   - `The upstream rejected this request under its content policy.`（**1 条**：`#73 [HL]-GPT-0.13`，模型 `gpt-6.3-astra`）→ 内容安全策略拒答（`client`）。
   - 剩余 1 条为 `#73 [HL]-GPT-0.13` 通用提示 `请求被拒绝`（`status_code=400`，耗时 1826s），因语义过宽暂保守保留为 `unknown`。
3. **`type=2, ct=0` `stream_error_class='unknown'` 加密上下文校验失败盲区（1 条）**：
   - `The encrypted content for item rs_... could not be verified. Reason: Encrypted content item_id did not match the target item id.`（**1 条**：`#26 [KRL]-GPT-0.15`，`gpt-6.3-astra`，`handler_stop`）→ 与既往加密上下文错误同源，归类为 `client`。
   - 剩余 2 条（`#2 [SWBS]-GPT-0.16` `decode responses Lite request body: EOF` × 1、`#73 [HL]-GPT-0.13` `Upstream rejected the request` × 1）因样本极少且归因边界待观察，暂保守保留为 `unknown`。

---

## 二、今日完善内容与验收结果

- **修改前核心文件备份**：`/workspace/ops/rb8-v2-20261125/pre-daily-20261230/`（包含 `rb8.py`、`policy.json`、`weight_sql.py`、`test_rb8.py`、`test_weight_sql.py`、`manifest.json`、`acceptance.json`）。
- **代码改动（`/workspace/ops/rb8-v2-20261125/rb8.py` 与 `test_rb8.py`）**：
  1. `export_sql()` `type=5` `error_class`：`client` 分支新增 `does not support thinking.budget_tokens`、`rejected this request under its content policy`、`Encrypted content item_id did not match`、`The encrypted content ... could not be verified` 4 条规则，将过去 24h `type=5 unknown` 从 **10 条降至 1 条**（降幅 **90.0%**）。
  2. `export_sql()` `type=2, ct=0` `stream_error_class`：`channel` 分支新增 `coalesce(btrim(end_error),'') = '' AND end_reason IN ('eof','scanner_error','upstream_progress_timeout')`（在已满足 `status='error'` 且非客户端断连前提下），直接关闭 10 条 46–104s 无文本静默流 EOF 漏计盲区；`client` 分支同步补齐上述 4 条客户端规则。过去 24h `stream_error_class='unknown'` 从 **13 条降至 2 条**（降幅 **84.6%**）。
  3. `test_rb8.py`：新增 `test_20261230_empty_end_error_eof_and_thinking_budget_content_policy_client_rules` 回归测试，覆盖 SQL 规则存在性与 `timing_measured=False` 静默 EOF 触发 `channel_fault` / `cap30` 的端到端链路。
- **测试与验收结果**：
  - `test_rb8.py`：**12 passed, 0 failed**
  - `test_weight_sql.py`（本地隔离 PG17，`production_access=false`）：**ok=true, 10 cases passed**（10 channels / 92 abilities）
  - `rb8.verify_install()`：**OK**（8 项资产 SHA256 全部一致）
  - `rb8.py --preflight`（只读 `check-only`，`applied=false`，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20261230-114147+0800`）：**`state=verified`**（`managed_channels=10`、`managed_abilities=92`、导出 `row_count=5332`、模拟变更 8 条 `abilities.weight`、`channel_changes=0`、`only_ability_weight_changed=true`、`production_write_attempted=false`、`uncertain_latch_set=false`）。
- **Manifest 变更**：
  - 旧 `manifest.json` SHA256：`6a596dabacb1894465e32d04719348a5c689bbcd44523b7ded8d2b4de2584d4e`
  - 新 `manifest.json` SHA256：`31928518095a201b30d78dd6ac64e4d38bdefe100075b0ac0f848deefce9320d`
- **Bundle 归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20261230-daily-review/` 已归档并镜像到 `/workspace/ops/rb8-v2-20261125/runtime-bundle-current/`（保留全部旧 bundle）。
- **脱敏复盘文档路径**：`/workspace/ops/channel-weight-only/learning/docs/daily-review-20261230.md`（并同步至仓库 `docs/daily-review-20261230.md`）。
