# 降级路径复盘 · 七牛云 Conatus Free 轮（Scout 522 + Verify 3 条 + Deepen 5 条）

> 对象：`qiniu/conatus-free`（2026-12-26 21:14–21:40，1536.0s，rc=0）——**DEGRADED BUT REPORT GENERATED**，不是「无降级完全成功」。
> 对照：火山方舟两轮（deepseek 349.4s / kimi 555.3s）`node_errors={}`、`verify_degraded=0`、`deepen_failures=0`。
> 代码基线：`arcanum-spark` `a96626a`；产物：`ic27-tmp/demo-run-20261226-real/real-out/report.{json,md,html,sarif}`、`summary.json`、`real-stdout.txt`。

## 一、事实时间线（按流水线顺序）

| 阶段 | 发生了什么 | 代码落点 | 产物证据 |
|---|---|---|---|
| ① Scout | 调用异常（HTTP 522）→ `except` 捕获 → `res.node_errors["scout"]="InternalServerError: Error code: 522"` → 调用 `self._dry_scout(files, res.agent0_findings)` 兜底：把 11 条 Agent0 命中**机械**转成 11 条假设（title/vuln_type/file_path/line_start/line_end/code_snippet 取 Agent0 命中；attack_path/suggested_verification 用 dry 占位文案；confidence="high"） | `pipeline.py:291-294`（捕获+降级）、`pipeline.py:169-187`（`_dry_scout`） | stdout L6 `[Pipeline] ⚠ Scout 失败，降级为规则基线假设: Error code: 522`；`report.json meta.node_errors.scout`；`conclusion` 仍写「定稿 5 条 CONFIRMED 漏洞」 |
| ② Verify | **未整段失败**；11 条逐假设调用中 3 条 invoke 重试 1 次仍 522 → `_degraded_verification`：`verdict=UNCERTAIN`、`confidence=0.3`、`verification_method="none(degraded)"`、`degraded=true`、`degraded_reason="tool-fail"`、evidence `[verify 降级人工复核] invoke 失败（含 1 次重试）：Error code: 522` → H3 / H7 / H8 | `verify_agent.py:733-734`（invoke 失败/超时→降级）、`verify_agent.py:561-576`（`_degraded_verification`）、`verify_agent.py:539-558`（`tool-fail` 归类） | `meta.verifications` H3/H7/H8（degraded=true, tool-fail）；`meta.verify_degraded=3` |
| ③ Deepen | 对 8 条 CONFIRMED 逐条推演：**3 条成功**（`AC-1`=H2 `.github/copilot-instructions.md`、`AC-4`=H6 `docs/AGENT_GUIDE.md`、`AC-6`=H10 `src/rewards.py` PIT-E-23）；**5 条失败**（`AC-0`=H1 为 HTTP 400 `` `tools` must not be an empty array ``；`AC-2`=H4、`AC-3`=H5、`AC-5`=H9、`AC-7`=H11 为 HTTP 522）→ 失败链写确定性占位 `AttackChain`（impact 前缀 `【Deepen 格式解析失败·需人工复核】原假设：…；模型原始输出节选：[invoke error] …`）+ `ChainList.failures=5` | `deepen_agent.py:311-358`（`_deepen_one`：invoke 异常→`None, "[invoke error] ..."`）、`deepen_agent.py:411-426`（占位链+failures） | `meta.deepen_failures=5`；`attack_chains[0,2,3,5,7]` 占位；stdout `[Deepen] 第 1/8、3/8、4/8、6/8、8/8 条链解析失败（降级占位）` |
| ④ Arbiter | 正常返回；以 8 条 CONFIRMED 中的 5 组进入 findings（`.github PIT-T-46`、`.cursor PIT-T-46`、`AGENT_GUIDE PIT-N-06`、`rewards PIT-E-23`、`rewards PIT-T-51`） | `pipeline.py:387-406` | `conclusion` 明写「定稿 5 条 CONFIRMED 漏洞」；raw_matches 16=11(Agent0)+5(Arbiter) |
| ⑤ Report | 合并 Agent0 行（7）+ Arbiter 5 条（同键并入 5 个 Agent0 行）→ 7 findings；meta 保留 node_errors / verify_degraded / deepen_failures / 占位链；md/html 渲染「⚠ 节点降级披露」 | `pipeline.py:421-452`、`report_agent.py` | `report.md`: 「## ⚠ 节点降级披露 - **scout** 失败已降级为确定性路径：…522」+「【攻击链完整性说明】…仅 3 条推演可用…其余为推演失败（400…；522）」+「【待复核（UNCERTAIN，已排除出 findings）】H3…H7…H8…」；`report.html` 同样含 522(8)/节点降级(1)/Deepen(5)；`summary.json` 含 `deepen_failures:5` 与 `node_errors` |

## 二、逐问回答（GPT建议25 §二.2 五问）

**1）Scout 522 后，具体由哪个组件触发兜底？**
`codeark/graph/pipeline.py` 的 `CodeRiskGraph.run()` 里 `try: res.hypothesis_set = await run_scout(...)` 的 `except Exception` 分支（L291-294）：记 `node_errors["scout"]` 后调用 `self._dry_scout(files, res.agent0_findings)`（L169-187）。触发者是**编排器 pipeline 自己的异常处理**，不是 Scout agent 内部重试/不是独立组件。

**2）兜底使用的是 rule baseline 还是其他模型输出？**
**纯 rule baseline（Agent0 PITAX 命中），无任何其他模型输出。** `_dry_scout` 把 `res.agent0_findings` 的 11 条确定性命中逐条转成 11 条假设（`vuln_type=f.get("type")`、`file_path`/`line` 取命中点，attack_path/suggested_verification 是 dry 占位模板字符串）。Verify 降级的 3 条也不调模型：`_degraded_verification` 直接构造 `UNCERTAIN/degraded`；Deepen 占位链只嵌入错误文本（`[invoke error] Error code: …`），无模型输出。

**3）后续 Verify、Deepen、Arbiter 是否明确知道 Scout 已降级？**
**没有结构化的告知。** 调用签名里没有降级标志：`run_verify_split(verify_hypothesis_set, files, model, prompt_files, ...)`（pipeline L336-341）、`run_deepen(confirmed, files, model, prompt_files, ...)`（L373-378）、`run_arbiter(verify_hypothesis_set, verifications, attack_chains, model)`（L395-398）；`node_errors` 只在 `GraphResult` 汇总并最终进报告 meta，下游不读它。
另外 `hypothesis_source` 初值/默认是 `"scout"`（`pipeline.py:95`），兜底时**没有改成降级标记**——report.json 的 `meta.hypothesis_source` 仍为 `"scout"`，只看该字段无法区分假设来自 Scout 还是 `_dry_scout`。
唯一弱线索：假设文本里的 `attack_path` 是 dry 占位串（`PITAX 规则确定性命中（dry-run 占位）`），模型可能从内容看出（qiniu stdout 的 Arbiter 推理里确实提到「假设 JSON 中 attack_path…仅作为断言文本核对」），但这不是显式信号。

**4）最终报告有没有保留降级原因及其影响范围？**
**有，分四层保留**：
- `report.json meta`：`node_errors.scout="InternalServerError: Error code: 522"`、`verify_degraded=3`、`deepen_failures=5`；`verifications` H3/H7/H8 的 `degraded=true`/`degraded_reason="tool-fail"`/evidence 文本；`attack_chains` 5 条占位（含原假设 + 错误节选）；
- `report.md/html`：「⚠ 节点降级披露」小节（scout 522）、「【攻击链完整性说明】」(3 usable / 5 失败，写明 400 与 522)、「【待复核（UNCERTAIN，已排除出 findings）】」(H3/H7/H8 注明 verify 降级原因)；
- `summary.json`：`deepen_failures:5`、`node_errors`；
- stdout：`[Pipeline] ⚠ Scout 失败…522`、`[Deepen] 第 N/8 条链解析失败（降级占位）` ×5、`⚠️ Node degradation [scout]: InternalServerError: Error code: 522`。
**影响范围**：假设层 11 条全部来自 rule baseline（无 Scout 语义增量假设）；裁决层 3/11 条是降级 UNCERTAIN（H3/H7/H8，**不得当作真实 UNCERTAIN 采信**，也不得当作模型已判过）；攻击链 5/8 条占位；最终 findings 7 行（其中 5 行与模型 5 条合并）与 risk_score 24 均建立在上述降级之上。

**5）是否存在「Scout 失败后仍被报告标记为正常完成」的情况？**
**没有完全静默/假正常**：`node_errors`、`verify_degraded`、`deepen_failures` 与占位链均在报告 meta 与 md/html 披露，audit 上可追。
但**有 4 处容易误导的残留，应作为缺陷/改进点记录（不构成「标记为正常」）**：
1. `meta.hypothesis_source` 仍为 `"scout"`——应为 `scout_fallback_rule_baseline` 之类（上游语义与实际来源不符）；
2. `rc=0` + 五产物齐全 + `confirmed_verifications=8` 等 summary 计数**不带 degraded 信号**——「rc=0 ≠ 所有 Agent 成功」；须同时看 `meta.verify_degraded=3` / `node_errors`；
3. 占位链统一文案「**Deepen 格式解析失败**」——但本轮 5 条失败的实际根因是 **invoke 失败**（1×HTTP 400 `tools must not be an empty array` + 4×HTTP 522），不是输出解析失败；文案会误导归因；
4. Arbiter 的 `conclusion` 仍写「定稿 5 条 CONFIRMED 漏洞」而未在同段标注 Scout 降级/3 条验证降级/5 条链占位（披露在 meta 与 md 专节，不在 conclusion 正文）。
结论定性：七牛云轮 = **DEGRADED BUT REPORT GENERATED**（GPT建议25 口径）；下游验证/合议在**不知情**下基于 rule-baseline 假设完成了正常流程——这正是 P2-2 `degraded_reason` / RunStatus / UNKNOWN 设计与 P2-3 引擎要把「降级事实显式传给下游或阻断」的直接理由。

## 三、附：Deepen 400 的兼容性观察（非模型能力结论）

`AC-0` 占位文本中的原始错误：`[invoke error] Error code: 400 - {'error': {'message': '`tools` must not be an empty array. Either provide at least one tool or omit the field entirely. ...`}}`。
- Deepen 的 Agent 是**无工具**（`tools=[]`）+ structured output 的调用；该供应商对空 `tools` 数组直接 400（火山方舟同流程两轮 0 次出现）。这是**供应商请求兼容性差异**，不是 qiniu 模型「输出格式差」。
- 其余 4 条为 522（Cloudflare 源站超时，之前单测也见间歇 522）。七牛云一轮共 9 次供应商侧异常（Scout 1×522 + Verify 3×522 + Deepen 4×522 + 1×400），全部来自 Conatus Free；火山两轮 0。
- 该观察交 A6（真实模型 P2 Gateway 集成，独立阶段）作为需要归一化的错误样例：`tools` 字段省略策略、522 归类、400 归类；P2-2 Mock gateway 的 6 类故障（含 port_unavailable / timeout / response_lost）尚未接真实供应商（NOT TESTED）。
