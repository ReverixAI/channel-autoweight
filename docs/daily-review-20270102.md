# 主站自动调权算法每日异常复盘与完善（2027-01-02）

- **复盘窗口（北京时间 CST / UTC+8）**：`2027-01-01 11:30` 至 `2027-01-02 11:30`
- **在管范围**：11 渠道 / 100 权能（GPT 6 渠道 36 权能 + CC 5 渠道 64 权能；`#108 [BL]-GPT-0.10` 维持停用）
- **生产写入**：无（仅只读诊断与 `--preflight` 验收，未改生产库、未改启停或权重）

---

## 1. 过去 24 小时运行总览与关键事件

- **调权执行**：24h 内共 21 个运行目录（16 轮正式 `--apply` 全部 `verified_write`，5 次只读 `--preflight` 全部 `preflight_ok` / `verified`），无 `UNCERTAIN.json` 闩锁触发，无 `channels.weight` 误改。
- **`#113 [WL]-GPT-0.12-6.1T` 两次故障停用与满 6h 恢复时间线**：
  1. `2027-01-01 14:47–16:37`：`gpt-6.1-terra` 持续出现等待 60–87s 的上游 HTTP 400 `Invalid request`（第 433 轮 19/142 = 13.38%），按常设授权首次停用 >=6h，`2027-01-01 22:46` 恢复。
  2. `2027-01-02 00:35–01:36`：恢复后再次复发同类 60–87s 上游 HTTP 400（第 438 轮 11/81 = 13.58%），于 `01:39:25` 第二次原子停用 >=6h，于 `07:46:43` 满 6h 恢复纳入托管（`abilities.weight=15`）。
  3. **持续观察提示**：`07:46` 恢复后至 `11:30` 共处理 43 次请求（42 成功 / 1 失败），其中 `08:25:53` 再次出现 1 次 65s HTTP 400 `Invalid request`，`09:33–11:35` 暂未复发（仅低量流量），后续例程需继续重点盯防；如再出现持续复发，新规则将立即将其计入 `channel_fault` 并触发自动压权。

---

## 2. 过去 24 小时在管渠道与 `gpt-6.2-sol` 表现（只读快照，排除测试 token）

共统计 143,468 条在管渠道日志（`type IN (2, 5)`，`token_id NOT IN (0, 38, 1305, 1318)`）：

| 渠道编号与名称 | 总请求 | type=2 | type=5 | type=2 ct=0 | type=2 ct=0 (>=10s) |
|---|---:|---:|---:|---:|---:|
| #2 [SWBS]-GPT-0.16 | 48,620 | 48,507 | 113 | 211 | 75 |
| #23 [BL]-GPT-0.13 | 18,481 | 18,481 | 0 | 64 | 32 |
| #26 [KRL]-GPT-0.15 | 36,736 | 36,684 | 52 | 100 | 65 |
| #67 [BL]-CC-1.1 | 1,830 | 1,828 | 2 | 0 | 0 |
| #68 [HL]-CC-1.1 | 2,615 | 2,615 | 0 | 0 | 0 |
| #72 [HL]-CC-0.9 | 469 | 469 | 0 | 0 | 0 |
| #73 [HL]-GPT-0.13 | 29,687 | 29,682 | 5 | 356 | 229 |
| #106 [MDKJ]-CC-0.9 | 1,751 | 1,751 | 0 | 0 | 0 |
| #113 [WL]-GPT-0.12-6.1T | 492 | 427 | 65 | 0 | 0 |
| #114 [O10]-CC-0.9 | 1,774 | 1,774 | 0 | 0 | 0 |
| #116 [O10]-GPT-0.10 | 1,013 | 1,013 | 0 | 0 | 0 |

### `gpt-6.2-sol` 过去 24 小时表现
| 渠道编号与名称 | 总请求 | 有效输出(ct>0) | type=5 错误 | 平均端到端速率(token/s) | 耗时 P50(s) | 平均耗时(s) |
|---|---:|---:|---:|---:|---:|---:|
| #2 [SWBS]-GPT-0.16 | 24,099 | 24,013 | 30 | 33.38 | 3.00 | 6.24 |
| #23 [BL]-GPT-0.13 | 11,224 | 11,207 | 0 | 28.00 | 3.00 | 5.81 |
| #26 [KRL]-GPT-0.15 | 17,568 | 17,529 | 33 | 18.16 | 5.00 | 6.49 |
| #73 [HL]-GPT-0.13 | 16,266 | 16,260 | 0 | 27.84 | 3.00 | 4.62 |

> 观察：`#2 [SWBS]-GPT-0.16` 速率持续领跑（24h 均值 33.38 token/s，最近 1h preflight 41.40 token/s）；`#26 [KRL]-GPT-0.15` 24h 端到端速率仍明显偏慢（18.16 token/s，P50 5.00s），本次 preflight 窗口 GMM-EM 分层显示其 `gpt-6.2-sol` 低质量占比 58.1%（超额 +16.7%，z=9.61），自动压制 ×0.216（权重维持低位 6→7）。

---

## 3. 过去 24 小时 `rb8.py` 分类盲区深度诊断

在 237 条 `type=5` 与 731 条 `type=2 ct=0` 日志中，回放修改前 `rb8.py` 规则发现：

1. **高耗时假 HTTP 400 上游卡死盲区（64 条 `unknown` + 1 条误归 `client`，共 65 条，全部集中在 `#113 [WL]-GPT-0.12-6.1T` `gpt-6.1-terra`）**：
   - 64 条 `Invalid request (HTTP 400). No specific invalid field was provided.`（耗时 **60–87s**，均值 **69.6s**）全部落入 `error_class='unknown'`，占全部 65 条 `type=5 unknown` 的 **98.5%**。
   - 1 条 `Invalid request parameters, please check the request body and try again`（耗时 **74s**）被无条件命中 `client` 规则。
   - **算法后果**：因 `rb8.py` 仅将 `channel_fault + explicit_empty` 计入 `faults`，导致 `#113 [WL]-GPT-0.12-6.1T` 在第 433 轮（19/142 = 13.38%）与第 438 轮（11/81 = 13.58%）的 `channel_fault` 均为 **0**，未能触发 `cap30 & no-increase` 或故障速降护栏（第 438 轮权重仅 15→13）。
   - **7 天历史核验（2026-12-26 至 2027-01-02）**：`Invalid request (HTTP 400) ... No specific invalid field was provided` 共 64 条，100% 耗时 >=60s（0 条 <30s）；真实客户端 `Invalid request parameters` 仅出现在 `#23 [BL]-GPT-0.13` 共 4 条，耗时全部为 3–14s（<30s）。因此以 `use_time >= 30` 为护栏区分“上游长时间卡死返回通用 400”与“客户端快速参数校验失败”零误伤。
2. **Anthropic 顶层 `system` 参数客户端格式错误（1 条 `unknown`，`#67 [BL]-CC-1.1` `claude-sonnet-5-6`，`01-01 19:27`，耗时 2s）**：
   - 错误信息：`messages.0: use the top-level 'system' parameter for the initial system prompt; ...`，属明确客户端请求格式错误，应归 `client`。
3. **`type=2 ct=0` 核查**：
   - `stream_error_class='unknown'` 为 **0 条**；`#73 [HL]-GPT-0.13` 等渠道的高耗时 `ct=0` 主要是 `client_gone`（`#73` `gpt-6.3-astra` 329 条 / `>=10s` 216 条），其余 `handler_stop`、`eof`、`upstream_progress_timeout` 均已准确归类。

---

## 4. 今日代码与测试完善

- **`/workspace/ops/rb8-v2-20261125/rb8.py`**：
  - `type=5` `channel` 分支新增两条带 `use_time >= 30` 护栏的规则：
    - `(use_time >= 30 AND content ILIKE '%Invalid request (HTTP 400)%' AND content ILIKE '%No specific invalid field was provided%')`
    - `(use_time >= 30 AND content ILIKE '%Invalid request parameters, please check the request body and try again%')`（置于 `client` 分支之前，确保 `<30s` 真实客户端参数错误仍归 `client`）
  - `type=5` `client` 分支新增：`content ILIKE '%use the top-level ''system'' parameter for the initial system prompt%'`
  - `type=2 ct=0` `stream_error_class` 同步镜像上述全部 3 条规则（2 条 `channel` + 1 条 `client`）。
- **`/workspace/ops/rb8-v2-20261125/test_rb8.py`**：
  - 新增回归测试 `test_20270102_slow_http400_invalid_request_channel_and_system_prompt_client_rules`（总计 15 个单测）。

---

## 5. 测试验收与资产同步

- **回放 24h 真实日志**：`type=5 unknown` 从 **65 / 237（27.4%）降至 0 / 237（0.0%）**；`type=2 ct=0 unknown` 维持 **0**；`#113 [WL]-GPT-0.12-6.1T` 65 条 60–87s 故障全部归入 `channel`；`#67 [BL]-CC-1.1` 1 条格式错误归入 `client`。
- **`test_rb8.py`**：**15/15 通过**（0 failed）。
- **`test_weight_sql.py`（本地隔离 PG17，`production_access=false`）**：**10/10 通过**（`channels=11, abilities=100`）。
- **`rb8.verify_install()`**：**通过（`ok`）**。
- **只读 `rb8.py --preflight`**：**通过（`state=verified, mode=check-only, applied=false, managed_channels=11, managed_abilities=100, simulated_ability_changes=8`）**，运行目录 `/workspace/ops/channel-weight-only/runs/rb8-20270102-113517+0800`。
- **修改前备份**：`/workspace/ops/rb8-v2-20261125/pre-daily-20270102/`
- **新运行时归档**：`/workspace/ops/rb8-v2-20261125/runtime-bundle-20270102-daily-review/`（并已镜像至 `runtime-bundle-current/`，保留所有旧 bundle）。
- **`manifest.json` SHA256**：
  - 旧：`e1cc45685cb274c70f4d366a6108372801ce042385362b9b62bd6885f3417340`
  - 新：`83445623057028a4a154acf9f5984a035d2f18aa915e0719ae9525ebea686785`
