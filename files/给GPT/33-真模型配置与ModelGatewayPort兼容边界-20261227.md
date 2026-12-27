# 真模型配置与未来 ModelGatewayPort 的兼容边界（GPT建议25 §二.3 的回答）

> 记录：ZCode，2026-12-27。依据：三轮真模型运行记录（`reports/real_model_reference/`）、`arcanum-spark` `a96626a` 读码、P2-2 交付（`contracts.py`/`ports.py`/`adapters/model_gateway.py`/`tests/test_model_gateway_ledger.py`）。
> 口径：分「已证实」与「未验证 NOT TESTED」；**不把 A 线 demo 成功等同于 P2-2 Gateway 实现已通过验证**（与 GPT建议25 一致）。

## 1. 主项目三轮实际配置（已证实）

- 共享 env：`ARCA_MODEL` / `ARCA_BASE_URL` / `ARCA_API_KEY`（值不落盘、只进子进程）/ `ARCA_TIMEOUT=300`；`ARCA_DEPLOYMENT` 未设。
- `make_stage_models_from_env()`（`codeark/models/factory.py:775+`）走 shared 分支：四阶段共用同一 `EndpointConfig`（按 config 缓存同一 model 对象）→ **四个阶段同一个模型配置**。
- `EndpointConfig` 默认：`api_style="chat_completions"`、`tool_format="standard_json"`、`structured_output_support="json_schema"`、`reasoning_effort="default"`；本轮未设 per-stage 覆盖变量。
- `meta.provenance.models/endpoints` 为 null 的原因：`collect_provenance()`（`codeark/provenance.py:108-110`）只读分阶段 `ARCA_<STAGE>_MODEL` / `ARCA_<STAGE>_BASE_URL`；本轮用共享 `ARCA_MODEL` / `ARCA_BASE_URL`，不写入这两个字段（事实记录，不是没配模型）。

## 2. 供应商 JSON Schema 输出是否真实受支持（未证实 → NOT TESTED）

- 读码（a96626a）：`structured_output_support` 只出现在 `EndpointConfig` 校验（`routing.py:45/64/98`）与 factory 的路由默认值里；`make_openai_compatible_model()`（`factory.py:405-490`）构造 `OpenAIModel(model_id=…, params=…, client_args=…)`，**没有把它映射成 `response_format`/JSON Schema 请求参数**。→ 「配置声明 json_schema」≠「请求带 JSON Schema 强约束」。
- 实际结构化输出：Strands 的 `structured_output_model=`（Scout→`HypothesisSet`、Verify→`VerificationResult`、Arbiter→`FinalReport`）+ 主项目解析/重试/兜底（`_normalize_final_report`、`_parse_chain_output` 等）；是否可用由 Pydantic 解析结果决定。
- 供应商兼容性现象：七牛云 Conatus Free 有一次 Deepen 调用返回 `HTTP 400: tools must not be an empty array`（原文在 qiniu `attack_chains[0]` 占位链）；火山方舟 Token Plan 两轮无此现象。这至少说明不同供应商对「无工具 Agent / 结构化输出」请求形态的兼容性不同（是否确因 Strands 发送空 `tools` 字段，本轮未抓包，**待 A6 复核**）。
- 三轮 demo 产出合法 JSON 报告，只能证明「主项目该路径 + 这两家供应商在当前调用形态下能用」；**不证明**供应商按 JSON Schema 强约束，也不证明未来 P2 Gateway 已通过（A6 单独测）。

## 3. usage / finish_reason / structured output / 异常归一化

- **主项目本轮**：`report.json meta` 无 per-call usage / finish_reason / 响应原文（这些只散落在 stdout 大文本与报告产物里；无结构化调用账本）→ 主项目层面 NOT TESTED / 无实现。
- **P2-2 arena Mock 层（已交付）**：
  - `ModelCallRequest`（`contracts.py:373-397`）字段：`request_id / attempt / operation_id / stage / model / messages / response_format / max_tokens / temperature / timeout_s`；
  - `ModelResponse`（`contracts.py:401-427`）字段：`request_id / attempt / operation_id / content / parsed / usage（{"model_reported": {}, "gateway_measured": {}}）/ model_id / model_version / finish_reason / latency_s`；
  - `MockModelGateway` 返回固定 `usage`（prompt/completion tokens=0、latency 0.0）、`finish_reason="stop"`；不接真实供应商；
  - 每 attempt 一条 `CallLedgerEntry`（`adapters/model_gateway.py:45-71`）：`request_id/attempt/operation_id/stage/model/prompt_hash/request_sha256/status/billing_state/cost`；
  - 6 类故障：`structured_output_invalid` / `timeout` / `rate_limited` / `response_lost` / `quota_exceeded` / `port_unavailable`（`FaultType`），落点由 `tests/test_model_gateway_ledger.py` 覆盖。
- **结论**：字段形状在 Mock 层已就位；真实供应商的 usage 字段名/缺失、finish_reason 归一化（长度截断 vs 自然停止）、structured output 失败语义 → **未验证，归 A6**。

## 4. 超时 / 响应丢失 / 5xx：明确失败 vs 执行状态未知

- **P2-2 Mock（已测试）**：
  - `timeout` / `response_lost` → 账本 `status=UNKNOWN` + `billing_state="possibly_billed"`（不记零费用）+ 抛 `ModelCallUnknownError(request_id, attempt, operation_id)`，**默认禁止自动重发**；
  - `rate_limited` → `RATE_LIMITED`；`quota_exceeded` → `QUOTA_EXCEEDED`；`port_unavailable` → `FAILED`；`structured_output_invalid` → `FAILED`；
  - F2 满额 / 预算不足：发出前拒绝（fail-closed），旧账目与 UNKNOWN 保留。
- **主项目真跑（本轮实测偏差）**：七牛云 522 被 SDK 抛成 `InternalServerError`，pipeline 把它当**普通异常**降级（Scout→rule baseline 兜底 / Verify→`degraded UNCERTAIN, tool-fail` / Deepen→占位链）；**没有「可能已计费 / 执行状态未知」概念、没有调用账本、没有禁止自动重发语义**。400 同样只是一般 invoke error。
- **结论**：Mock 已把 `UNKNOWN / possibly_billed` 语义测通；真实供应商的异常→状态映射（哪些 HTTP/异常归 UNKNOWN、是否允许重试）**未验证 → A6**。

## 5. request_id / attempt / operation_id 三身份贯穿四阶段

- **P2-2 交付**：`tests/test_model_gateway_ledger.py` 的 `TestThreeIdentities` / `TestLedgerFields` 已测：request_id 不变、attempt 递增、operation_id 每 attempt 唯一、每 attempt 一条账本（R3 §4.4 三身份）。
- **主项目真跑**：三轮没有 request_id/attempt/operation_id 账本；Strands 直调供应商，报告里无此三身份 → **未贯穿 real pipeline，A6 接口对接时补**。

## 6. 对 P2-2 验收的含义（ZCode 建议）

- 本节回答的是 GPT §二.3 的「兼容边界」问题：A6 范围内仍属未验证的，应明确标 **NOT TESTED**，不当作 P2-2 已完成项；
- P2-2 只对 Mock 层的上述语义负责（tests 覆盖）；A 线真模型 demo 的成功不能代替 P2-2 Gateway 验证，也不构成 A6 的开工授权（GPT 原话：A6 需独立确认范围、费用、密钥保护、调用边界）。
