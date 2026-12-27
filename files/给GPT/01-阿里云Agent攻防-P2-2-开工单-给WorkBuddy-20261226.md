# 阿里云 Agent 攻防 · **P2-2 开工单（第二批：阶段日志 + Mock 网关与调用账本 + 证据桥 + EvidenceStore 冲突检测）** · 给 WorkBuddy · 2026-12-26

> 状态：正式开工单（可执行）。依据：P2 任务书 v3.1（GPT建议24：**二审通过 T1 ACCEPTED**）§3.7 表的 **P2-2 行** + §十一 C.1–C.5 + §十二 F1–F5；用户 2026-12-26 定序「**先再做一轮题 → 再开 P2-2**」——做题已达成（火山方舟两轮真模型 demo，WORK_LOG 补二百四十一 / 二百四十三）→ **现进入 P2-2**（用户已授权）。
> **v1.1（2026-12-26 深夜）**：依 **GPT建议25**（对三轮真模型 demo 对比的裁定 + 对 P2-2 交付的提前要求）追加 **§六**（A1–A5 必须、A6–A8 后续、证据包结构）；与正文冲突时以 §六 为准。
> **先读**：`三伙伴-任务书/阿里云Agent攻防-P2-四Agent流水线Mock闭环-给WorkBuddy-20261226.md`（**v3.1**，sha16 `f74114a67b561ade`）的 §二、§三 3.1–3.4、§四（验收表）、§十 A（M3 / M5 / M8 / M11 等）、§十一 B（Q2 / Q4 / Q5）、§十一 C.1–C.5、§十二 F1–F5；R3 §4.4（ModelGatewayPort 三身份 + 账本）、§4.7（journal 十事件 + write-ahead）、§5.4（`run_persisted` 唯一完成标记 / 持久化顺序）、§5.5（`operation_id` 与稳定 ID 规则）；R3.1 A / B / C 全文。
> **基线**：agent-arena HEAD `ce9e4dd`（未 commit；porcelain ~253）；全量 **555 OK**（skipped=3：WSL + 2 NOT TESTED；expected failures=6）；verify-arena.sh PASS；`arcanum-spark` master `a96626a` 只读；冻结 `docs/架构-v0.2.3e-20261223.md` 不改。
> **授权边界（F6）**：本开工单 = 用户已授权 **仅 P2-2**（含 F1–F5 对已签收 `contracts.py` / `ports.py` 的契约增量）；**P2-3 / P2-4 仍未授权**；不接真实模型 / 真实赛事；不改主项目；不 commit / push（除非用户另授权）。

## 一、本批只做这些（严格清单）

### A. 契约增量（修改已签收 `agent/analysis/contracts.py` / `ports.py` —— 仅 F1–F5 + §十一 C.1 字段，不准多改）

| # | 内容 | 要求（照原文，不自创） |
|---|---|---|
| F1 | `stage_models` 唯一权威 | `ConfigSnapshot` 增 `stage_models`（阶段→逻辑模型名字典）；**`AnalysisRequest.stage_models` 从契约中移除**（字段 + `to_dict` 键全删；不保留兼容字段、不得参与运行时路由；不存在双权威） |
| C.1 补 | `ConfigSnapshot` 增 `lang`（`zh` / `en`）与 `stage_timeouts`（阶段→`timeout_s` 秒） | 语义照 §十一 C.1 / Q5 / Q7 |
| F2 | 调用账本容量上限 | `ConfigSnapshot` 增 `max_model_calls_per_run`（**有限、显式、可测的整数**；**数值由 P2-2 按目标存储约束确定**并在回执写依据，确定前标 NOT TESTED——**不得没有容量边界就进入实现**）；满额 = **发出前拒绝新模型调用（fail-closed）**：不产生新请求、**不覆盖、不删除既有记录**、此前的 **UNKNOWN 账目必须保留**；该 run 余下流程按 R3.1 A.2 的 `internal` 类处置（是否允许 1 次新 run_id 重试按 A.2；新 run 重新计数） |
| F3 | `degraded_reason` 的 UNKNOWN 精确枚举 | 新增 **`MODEL_CALL_UNKNOWN = "model_call_unknown"`**（唯一成员）；三情形（**发送后超时 / 响应丢失 / 无法确认执行状态**）统一映射到该值；**不得映射为普通 FAILED、不得写 `other` / `tool_fail`**；报告、journal、调用账本使用**同一个原因标识** |
| F4 | ToolPort 结果契约字段清单 | `AnalysisResult.tool_calls` 每条按 R3 §4.2 全量 10 字段：`tool_call_id` / `stage` / `tool` / `hypothesis_id` / `args_digest` / `result_sha256` / `output_bytes` / `truncated` / `elapsed_ms` / `status`；**`ToolPort.execute` 的返回必须能提供这 10 字段所需信息**（不能只实现一个裸 dict 返回值却无完整记录） |
| F5 | Journal 事件契约 | 以 R3 §4.7 事件名与字段为**唯一规范**：`run_started` / `stage_started` / `stage_completed` / `model_call_requested` / `model_call_settled` / `tool_call_started` / `tool_call_completed` / `stage_artifact_written` / `run_finished` / `run_persisted`；**P2-2 不得自行改造事件协议**；M5 时序：`model_call_requested` 的 fsync 完成于端口调用之前、`tool_call_started` 的 fsync 完成于工具执行之前 |

> 注：F3 的枚举放在哪个字段/对象，照任务书 v3.1 与 R3 原文落位，回执里写明；**不许自创枚举名/字段名**。

### B. 新增实现文件（只许这几个）

| 文件 | 内容（对齐原文） |
|---|---|
| `adapters/analysis_journal.py` | `RunJournalPort` 的 arena 侧实现 `AnalysisRunJournal`：`{data_dir}/analysis_runs/<run_id>/journal.jsonl`，append-only，write-ahead + fsync；10 事件字段照 R3 §4.7；**`run_persisted` 是唯一持久化完成标记**（§5.4）；崩溃后读回：`model_call_requested` 无 `model_call_settled` = UNKNOWN / `possibly_billed`、**不自动重发**；`tool_call_started` 无 `tool_call_completed` = `interrupted_unknown`（默认不重放；仅 `side_effects="none"` 且 `idempotent=true` 的类别 1 工具可同 `tool_call_id` 重放）；阶段级 resume 支持但**默认关闭（fail-closed）**；`ResumeState` 形状照 R3 §4.7 |
| `adapters/model_gateway.py` | Mock 模型网关（`ModelGatewayPort` 实现）：确定性 `MockModel`（同输入同输出）；三身份 `request_id` / `attempt` / `operation_id`（例：`request_id="{run_id}:{stage}:{logical_key}"`、`operation_id="{request_id}:a{attempt}"`，照 R3 §4.4 表）；**每 attempt 一条账本**：`REQUESTED`（含 request_id / attempt / operation_id / stage / model / prompt_hash / request_sha256）→ 终态 `SUCCEEDED` / `FAILED` / `UNKNOWN` / `RATE_LIMITED` / `QUOTA_EXCEEDED`；**UNKNOWN 必带 `billing_state="possibly_billed"`（不记零费用）**；响应丢失 → 抛 `ModelCallUnknownError(request_id, attempt, operation_id)`、**默认禁止自动重发**；可注入故障 6 类：**结构化输出非法、超时、429、响应丢失、额度耗尽、端口不可用**；发出前 `remaining_budget()` 不足 → 不发出；满额（F2）发出前拒绝 fail-closed |
| `agent/analysis/evidence_bridge.py` | 证据桥：**分析结果与阶段产物 → arena EvidenceStore 索引行**（行类型：`analysis_run` / `analysis_agent0_finding` / `analysis_hypothesis` / `analysis_tool_call` / `analysis_verification` / `analysis_attack_chain` / `analysis_node_error` / `analysis_final_report`）；`operation_id = f"{run_id}:{kind}:{local_key}"` 幂等；稳定 ID 规则照 R3 §5.5（`A0:{h16}` / `H1..Hn` / `V:{hypothesis_id}` / `AC:{source_hypothesis_id}` / `TC:{stage}:{seq:04d}` / `NE:{stage}` / `FR`）；**拓扑序写**、父引用存在性校验（DAG）；**不得 import `agent.evidence_store`**（分层照 §3.1：只依赖 contracts + 注入端口 / 回调）； corroborate 见 §3.1 依赖方向 |
| `tests/test_journal_resume.py` | 事件集/字段（10 事件）、**M5 write-ahead + fsync 时序断言**、崩溃恢复（requested 无 settled → UNKNOWN 不重发；tool_call_started 无 completed → interrupted_unknown）、resume 默认关闭、`run_persisted` 唯一完成标记、`ResumeState` |
| `tests/test_model_gateway_ledger.py` | 三身份与重试账本（`request_id` 不变 / `attempt` 递增 / `operation_id` 每 attempt 唯一）、每 attempt 一条、6 类故障注入、UNKNOWN + possibly_billed 不记 0、不自动重发、**F2 满额测试**（满额拒绝 + 旧记录与 UNKNOWN 仍在 + 不产生新请求）、429 / 额度耗尽 / 端口不可用路径 |
| `tests/test_evidence_bridge.py` | 同 `operation_id` 重放不产生重复行；稳定 ID（`A0` 内容哈希、`TC` 重启不重复等，R3 §5.5 契约测试）；父引用完整/DAG；崩溃重启后索引与产物哈希一致 |
| `tests/test_evidence_store_conflict.py` | **M11** 冲突检测四支：同 `(operation_id, kind)` 且 `content_sha256` 同 → 幂等返回；不同 → 抛 `EvidenceConflictError`（字段 `operation_id` / `kind` / `existing_sha256` / `incoming_sha256`）；**新写入缺 `content_sha256` → 拒绝**（契约错误）；历史行缺该字段 → 保持现状回既有行 + audit 记 `evidence_legacy_no_hash`；`summary` / `parent_evidence_ids` 不参与内容哈希 |

### C. 允许修改（仅此三处，其余既有文件一律不动）

- `agent/analysis/contracts.py`、`agent/analysis/ports.py`：仅 F1–F5 + C.1 字段增量；**既有字段名/语义不改**。
- `agent/evidence_store.py`：**只加内容冲突检测**（M11）；既有调用方行为不变（同内容幂等返回照旧）。
- P2-1 既有测试如因 F1（移除 `AnalysisRequest.stage_models`）需要同步 → **只改必要行**，回执逐条列 diff 与理由（grep 现状：`tests/` 无 `stage_models` 引用）。
- 交付物：`reports/p2-2-实施回执-<日期>.md`、`reports/p2-2-测试输出-<日期>.txt`（全量 `-v` 原始输出 + verify-arena.sh 原始输出）。

## 二、不许做的（红线）

- **不提前做 P2-3 / P2-4**：`engine.py`、`agents/*`、`graph/pipeline.py`、`redact.py`、`agent/task_runner.py` 的 `engine` 分支、输入边界、quarantine 消费边界——全部不做。
- 不改任何其他既有文件（`task_runner` / `budget` / `limiter` / `checkpoint` / `gates` / `tool_registry` / `quarantine` / P1 `tools/**` / `verify-arena.sh` / 既有测试不相关断言）。
- 不引入第三方依赖（**stdlib only**；dataclass 非 pydantic）；本批**不接真实模型 / 真实网关**（Mock 闭环）；不改 `arcanum-spark` master、不改冻结 v0.2.3e；**不 commit / push**。
- 不把 dry-run 当 Mock；遇到需要裁决的事 → 回执单列 **BLOCKED**（不猜、不写）。
- 不自创字段名/枚举名/事件名（十事件名与 `MODEL_CALL_UNKNOWN` 照原文）。

## 三、实现要求（对齐任务书 v3.1）

- 字段名/语义一律以 R3 §4.4 / §4.7 / §5.4 / §5.5 + R3.1 + v3.1 §十一 C / §十二 F1–F5 原文为准。
- 账本：`REQUESTED` 字段照 R3 §4.4（含 `prompt_hash`、`request_sha256`）；终态 5 个；UNKNOWN 必带 `billing_state="possibly_billed"`、**不记零费用**；每 attempt 一条；重试同 `request_id`。
- `remaining_budget()` 来自 arena 账本（权威）；不足 → 不发出。
- `MockModel` **确定性**（同输入同输出），可按阶段或 `request_id` 注入 6 类故障。
- journal：append-only、write-ahead + fsync；`run_persisted` 唯一完成标记；`ResumeState` 照 R3 §4.7；resume 默认 fail-closed。
- 证据桥：经注入端口 / 外层调用写 EvidenceStore（`agent/analysis/**` 不 import `agent.evidence_store`，不破坏 `test_architecture_imports.py` 的 import 方向）；`adapters/**` 文件写入只允许 journal / artifact 目录（M8）。
- 测试只依赖 stdlib；全量跑前后查哨兵 `reports/.qa_verify_running`。
- 回归：**既有 555 项一个不改、全过**；`verify-arena.sh` PASS。
- 负控（请先自己做一遍，ZCode 复核会做）：去掉 write-ahead/fsync → `test_journal_resume` 必红；满额不拒绝 / 删旧记录 → `test_model_gateway_ledger` 必红；UNKNOWN 记 FAILED 或 0 费用 → 必红；去掉冲突检测 → `test_evidence_store_conflict` 必红。

## 四、验收（ZCode 独立复核 → GPT 终审）

- ZCode：读码 + 全量 555（+ 新增）全过 + `verify-arena.sh` PASS + 既有 555 未改 + 自写探针 + 负控（上节 4 条）。
- 通过后交 GPT 终审（**P2-2 步**）。
- 回执必须给「验收项 → 测试名」对照表，至少覆盖：**C**（EvidenceBridge 完整 / 幂等 / 恢复）、**D**（超时 / 429 / 响应丢失 → UNKNOWN / billing）、**H**（tool_call 中断 → interrupted_unknown）、**I**（三身份与重试账本）、**J**（run_persisted 崩溃窗口）、**K**（EvidenceStore 冲突检测）+ **F2 / F3 / F4 / F5 专测** + **M5 / M11**。

## 五、交付格式

回一盘：① 文件清单 + sha16；② 全量与 verify 的原始输出（带 `-v`）；③「验收项 → 测试名」对照表；④ **BLOCKED 清单**；⑤ 偏差 / NOT TESTED；⑥ 声明（未改其他既有文件、未动主项目/冻结、未 commit/push、未使用第三方、未接真实模型）。

## 六、GPT建议25 对 P2-2 交付的提前要求（2026-12-26，v1.1 追加）

**A1–A5 必须**（P2-2 交付时补齐）；**A6–A8 后续**（不在本批；**A6 不构成授权**）。

| 编号 | 要求 | 证据落点 / 分工 |
|---|---|---|
| A1 | 三轮原始运行记录、stdout、配置脱敏副本和报告产物纳入证据包 | `reports/real_model_reference/`（README.md、run_qiniu.json、run_deepseek.json、run_kimi.json、artifact_manifest.json、redaction_check.json）——**ZCode 拼装**（原始记录在仓外受控证据目录 `ic27-tmp/demo-run-20261226-{real,volc}/`；仓内只放脱敏副本；**不得含 API Key / Authorization Header / 原始环境变量 / 可能含凭据的请求头**） |
| A2 | 三轮 findings / hypotheses / verifications / attack chains 的逐条关联追踪 | `reports/real_model_reference/findings_traceability.csv`：`finding_id → hypothesis_id → verification_id → verification_status → confirmed_finding_source → attack_chain_id`（无对应项标 **N/A**，不人为补齐）；并回答 GPT 四问（一个 verification 是否允许确认多个 findings？一个 finding 是否可来自 Agent0 baseline？confirmed_findings 计数是否含合并/拆分/跨文件关联？risk_score 是否因此变化？）——**ZCode** |
| A3 | Scout 522 降级路径与 Deepen 失败路径复盘 | `reports/real_model_reference/degradation_analysis.md`：兜底由哪个组件触发、用 rule baseline 还是其他模型输出、Verify/Deepen/Arbiter 是否明确知道 Scout 已降级、报告是否保留降级原因及影响范围、有无「Scout 失败仍被标记正常完成」；七牛云那轮按 **「DEGRADED BUT REPORT GENERATED」** 记录（`rc=0 ≠ 所有 Agent 成功`）——**ZCode** |
| A4 | **证明 P2 MockModel 走真实四阶段 pipeline，而不是 dry-run shortcut** | `reports/p2_mock_e2e/{pipeline_execution.json, stage_trace.json, quarantine_trace.json, model_call_ledger.json, test_results.txt}`；测试断言 MockModel 走正常 Scout → Verify → Deepen → Arbiter → Report + 正常 prompt 组装 / Quarantine / ToolPort / 报告流程（**不得 `_dry_scout` / `_dry_verify` 捷径**）——**WorkBuddy**（本批测试补齐） |
| A5 | ModelGatewayPort 请求、响应、异常和 UNKNOWN 语义测试 | `reports/p2_gateway_contract/{request_response_cases.json, error_mapping.md, unknown_state_tests.json}` + 对应测试（与 `test_model_gateway_ledger.py` 对齐）——**WorkBuddy**（本批） |

**A6–A8 后续（不在本批）**：A6 = 至少一个真实模型的 P2 Gateway 端到端集成测试（**建议作为后续独立测试阶段；不构成本批授权或隐含开工**，需独立确认范围、费用、密钥保护、调用边界）；A7 = 多次重复运行（耗时 / 输出差异 / 降级频率）；A8 = K1 20 道 CSAW Web 题目测试（后续独立任务）。

> GPT 提醒：`rc=0 ≠ 所有 Agent 成功`；把今晚三轮测试正式纳入 P2-2 的参考证据附件、交付时补齐 A1–A5；「先不要为了追求更多漂亮数字而急着扩大测试规模」。

---

*ZCode 主会话，2026-12-26；P2-2 开工单（用户定序「做完题 → 开 P2-2」，做题已达成；含 F1–F5 契约增量，仅 P2-2；v1.1 增 §六 GPT建议25 要求）。*
