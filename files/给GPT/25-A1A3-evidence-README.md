# reports/real_model_reference · 真模型三轮参考证据（GPT建议25 · A1–A3）

> 拼装：ZCode，2026-12-27（依据 GPT建议25 §三/§四 的 A1–A5 与 P2-2 开工单 v1.1 §六）。
> 这三轮是 **A 线「真模型 demo」的参考基线**（主项目 `codeark` 四 Agent 流水线 + `demo/vuln-demo-repo` 靶场，`codeark_commit=a96626a`），**不是比赛得分、不是 K1 真题、不是 P2 Gateway 实测**。
> 原始记录在仓外受控目录 `ic27-tmp/demo-run-20261226-real/` 与 `ic27-tmp/demo-run-20261226-volc/`；本目录只放**脱敏副本 / 派生证据**。报告产物与 stdout 随 P2-2 终审证据包提供。

## 一、本目录文件

| 文件 | 内容 |
|---|---|
| `README.md` | 本文件（清单、口径、A2 四问回答） |
| `run_qiniu.json` | 七牛云 Conatus Free 一轮：配置（脱敏）、耗时、rc、summary、provenance、stdout 哈希 |
| `run_deepseek.json` | 火山方舟 Token Plan `deepseek-v4.1-flash-1214` 一轮：同上 |
| `run_kimi.json` | 火山方舟 Token Plan `kimi-k3.2-flash` 一轮：同上 |
| `findings_traceability.csv` | 逐 finding 的 hypothesis / verification / chain 追踪表（36 行 = 19 条 finding + 17 条验证链接行） |
| `degradation_analysis.md` | 七牛云 Scout 522 + Verify 3 条降级 + Deepen 5 条占位复盘 |
| `artifact_manifest.json` | 15 件报告产物 + 3 份 stdout + 本目录派生文件的字节数 / SHA-256 |
| `redaction_check.json` | 脱敏复扫结果（2 个 key 全文子串比对 + 4 类正则 → 全 0） |

## 二、三轮事实（与 `run_*.json` 对齐）

| run | 模型 | base_url | 秒 | rc | risk | agent0 | 假设 | 验证 | CONFIRMED 验证 | 最终 findings | 攻击链 | deepen_failures | node_errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qiniu | `qiniu/conatus-free` | `https://api.qnaigc.com/v1` | 1536.0 | 0 | 24 | 11 | 11 | 11 | 8 | 7 | 8 | 5 | `scout: InternalServerError: Error code: 522` |
| deepseek | `deepseek-v4.1-flash-1214` | `https://ark.cn-beijing.volces.com/api/plan/v3` | 349.4 | 0 | 37 | 11 | 7 | 7 | 5 | 12 | 5 | 0 | `{}` |
| kimi | `kimi-k3.2-flash` | `https://ark.cn-beijing.volces.com/api/plan/v3` | 555.3 | 0 | 41 | 11 | 8 | 8 | 7 | 14 | 7 | 0 | `{}` |

- 三轮共享 `ARCA_MODEL` / `ARCA_BASE_URL` / `ARCA_API_KEY`（不落盘，只进子进程 env）/ `ARCA_TIMEOUT=300`；`ARCA_DEPLOYMENT` 未设；四阶段共用同一模型配置；`dry_run=false`。
- `meta.provenance.models/endpoints` 为 null：`collect_provenance()` 读的是分阶段 `ARCA_<STAGE>_MODEL/BASE_URL`，本轮用共享 `ARCA_MODEL/BASE_URL`（已在本目录 run 文件中记明，避免误读为「没配模型」）。

## 三、`findings_traceability.csv` 字段口径

GPT 要求的列顺序：`finding_id → hypothesis_id → verification_id → verification_status → confirmed_finding_source → attack_chain_id`。本表在之前加了 `run/finding_index` 上下文、之后附 `verification_confidence / attack_chain_quality / file_path / vuln_type / severity / title / mapping_basis`。

- `finding_id`：`report.json` 的 `findings[i].id` 有值就用（Agent0 行为 `pitax-*`）；模型 finding 无 id → 用合成 `F{i:02d}`（i 为 findings 数组 0-based 下标；如 `F07`）。
- `hypothesis_id`：假设自身 id（`H1..Hn`）。
- `verification_id`：**合成为 `V:<hypothesis_id>`**。`VerificationResult` 没有独立 id 字段，逐假设拆分验证 1:1 以 `hypothesis_id` 为 join key（`meta.verifications[i].hypothesis_id`）。
- `verification_status`：`meta.verifications[i].verdict`（CONFIRMED / REFUTED / UNCERTAIN；无对应标 `N/A`）。
- `confirmed_finding_source` 三个值：
  - `agent0_baseline`：仅 Agent0 规则层（`agent=agent_0_sanitizer` 的 `pitax-*` 行，无合并模型 finding）；
  - `arbiter_llm`：仅 Arbiter 模型合议产出（无 `id`、`agent` 为空的行）；
  - `agent0_baseline+arbiter_llm_merged`：同 `(file_path, vuln_type)` 的 Agent0 行与 Arbiter 行在 `merge_agent0_baseline` 里去重合并为一行。判据：该行 `evidence_locations` 数 **多于** `meta.agent0_findings` 中同 `(file,type)` 的原始命中数（多出的 1 条来自被合并的模型 finding）。qiniu 5 行满足（3/4/2/3/2 vs 2/3/1/2/1；raw 16=11+5），deepseek / kimi 无合并。
- `attack_chain_id`：**合成为 `AC-{i}`**（`attack_chains` 数组 0-based 下标；AttackChain 无 id 字段）。映射规则：`run_deepen(confirmed)` 按 `confirmed` 列表顺序逐条推演、`asyncio.gather` 保序返回 → 第 i 条 CONFIRMED 验证对应 `attack_chains[i]`。`attack_chain_quality`：`usable` = 正常推演；`placeholder_failed` = 占位链（`【Deepen 格式解析失败·需人工复核】…`）。
- **mapping 规则（重要）**：`report.json` 的 findings **没有显式 `hypothesis_id` 字段**（`FinalReportFinding` schema 无此字段；Agent0 行更没有）。本表按 `(file_path, vuln_type)` 与 `CONFIRMED` 验证的假设匹配（验证沿同键取假设的 `file_path/vuln_type`）。**无匹配 → 全列 `N/A`，不人为补齐。** 每行 `mapping_basis` 写明该行依据。

### 三轮计数 / 合并 / 未入 findings 的事实

| run | agent0 原始命中 | agent0 去重行 | Arbiter 模型 finding | 最终 findings | raw_matches | grouped_findings |
|---|---|---|---|---|---|---|
| qiniu | 11 | 7 | 5（全部与 Agent0 5 行同键合并） | **7** | 16 | 7 |
| deepseek | 11 | 7 | 5（vuln_type 独立，不合） | **12** | 16 | 12 |
| kimi | 11 | 7 | 7（vuln_type 独立，不合） | **14** | 18 | 14 |

- Agent0 去重规则：`dedup_findings` 按 `(file_path, vuln_type)` 分组、保留最高 severity 行、`evidence_locations` 合并去重位置（11 命中 → 7 行：`.github/copilot-instructions.md` 2→1、`.cursor/rules` 3→1、`src/rewards.py` PIT-E-23 2→1，其余各 1）。
- 未进入 findings 的验证：**qiniu** H3/H7/H8 = UNCERTAIN（均 `degraded=true`，`degraded_reason=tool-fail`）；**deepseek** H2 = UNCERTAIN、H3 = REFUTED；**kimi** H5 = UNCERTAIN。REFUTED 在 ds 的 `conclusion` 里按 `refuted_on_intended` 口径透传（`report.json` 顶层键只有 `findings/attack_chains/conclusion/meta`，未导出该字段）。
- qiniu 的 2 个「无模型 finding」Agent0 行（`src/admin_panel.py` PIT-E-54、`src/config.py` PIT-E-57）对应 H7/H8，验证因 522 降级为 UNCERTAIN。

## 四、GPT 四问（A2）的回答

**Q1 一个 verification 是否允许确认多个 findings？**
机制上：findings 是 Arbiter LLM 按 `FinalReport` schema 生成的（`arbiter_agent.py`），schema/提示词不强制 finding 引用 hypothesis/verification；提示词只规定「CONFIRMED 才进 findings」「同 `(file_path, vuln_type)` 合并」「UNCERTAIN 排除」。**三轮观察到的方向是「多验证收敛到一条 finding」，不是「一验证拆多 finding」**：qiniu 8 条 CONFIRMED → 5 条模型 finding（H1+H2→`.github/copilot-instructions.md` 1 行；H4+H5→`.cursor/rules` 1 行；H9+H10→`src/rewards.py` PIT-E-23 1 行；H6、H11 各 1 行）；deepseek 5→5；kimi 7→7。三轮**无**「1 验证 → 多条 finding」实例；不能从本轮断言模型绝不会这样产出（schema 不禁止），但机制与产物都不支持把它当成已发生的现象。

**Q2 一个 finding 是否可来自 Agent0 baseline 而不是模型 hypothesis？**
是。每轮报告 findings 的前 7 行都是 `agent=agent_0_sanitizer` 的 Agent0 规则行（`merge_agent0_baseline` 把 11 条原始命中按 `(file_path, vuln_type)` 去重成 7 行，再与 Arbiter findings 合并）。qiniu 那 5 个 `agent0_baseline+arbiter_llm_merged` 行说明**同一条 finding 可以同时有 Agent0 与模型两个来源**：去重保留 Agent0 行字段（`id/agent/pitax/...`，无 `evidence`/`attack_path` 字段），`evidence_locations` 合并了双方位置。deepseek/kimi 的 Agent0 行与模型 finding 的 `vuln_type` 不同，因此并存不合并。

**Q3 confirmed_findings 的计数是否包含合并、拆分或跨文件关联？**
`confirmed_findings = len(report.json["findings"])`（`codeark/cli.py:204-220` 注释已说明「confirmed_verifications=CONFIRMED 判决数，confirmed_findings=最终报告 findings 数，两者可不等」）。因此它 =
  - **含合并**：跨来源同键去重、同源同键去重都只算一行（qiniu 16 raw → 7；deepseek 16 → 12；kimi 18 → 14）；
  - **不含拆分**：无拆分逻辑；
  - **跨文件关联不成行**：`ARBITER_SYSTEM_PROMPT` 要求 `file_path` 只写单一文件，跨文件组合利用写进该 finding 的 `attack_path`（如 ds/kimi 的文档投毒+配置载荷链）。
  - 它与 `confirmed_verifications`（8/5/7）口径不同，**不可比、也不是 1:1**；差值来自 Agent0 baseline 行 + 合并 + 验证未入 findings。

**Q4 risk_score 的计算是否会因为这些聚合行为产生变化？**
是。`risk_score = compute_risk_score(merge_agent0_baseline(final_report.findings, agent0_findings, findings_include_agent0=False))`（`pipeline.py:461-472`）→ **在去重合并后的最终 findings 行上**按 `severity` 加权：`critical=4, high=3, medium=2, low=1`，封顶 100（`pipeline.py:42,63`）。核验：qiniu 3×4+4×3=**24**；deepseek 3×4+7×3+2×2=**37**；kimi 3×4+7×3+4×2=**41**。若按 raw 行（16/16/18）或 CONFIRMED 数计分，结果都会不同——聚合行为直接决定分值。

## 五、边界 / NOT TESTED

- 每配置 N=1；**不能**据此得出稳定性、模型优劣排名（GPT建议25 已裁「证据不足」）。
- 非比赛得分；非 K1/官方题目（K1 NOT TESTED）。
- 与 P2-2 `ModelGatewayPort` Mock 无实现耦合（A6 之前未接真实模型）。
- 本目录无 API Key / Authorization Header / 原始环境变量值；复扫见 `redaction_check.json`。
