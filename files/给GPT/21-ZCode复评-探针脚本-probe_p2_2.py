# -*- coding: utf-8 -*-
"""probe_p2_2.py — ZCode 独立探针（P2-2）：F1–F5 / M11 / journal / gateway / bridge 机械核验。"""
import ast, dataclasses, hashlib, json, sys, tempfile, typing
from pathlib import Path
from unittest import mock

ARENA = Path(r"D:/desk-top/NVIDIA DGX Spark黑客松/Overflow/agent-arena")
sys.path.insert(0, str(ARENA))

from agent.analysis import contracts as C
from agent.analysis import ports as P
from adapters.analysis_journal import AnalysisRunJournal, ResumeState
from adapters.model_gateway import MockModelGateway, FaultType
from agent.analysis.evidence_bridge import EvidenceBridge, make_stable_id
from agent.evidence_store import EvidenceStore, EvidenceConflictError

results = []
def chk(name, cond, extra=""):
    results.append((name, bool(cond), str(extra)[:160]))
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra)[:120] if extra else ""))

# ---- F1 / C.1 / F2 fields ----
req_fields = {f.name for f in dataclasses.fields(C.AnalysisRequest)}
chk("F1.AnalysisRequest_no_stage_models", "stage_models" not in req_fields)
chk("F1.to_dict_no_stage_models", "stage_models" not in C.AnalysisRequest().to_dict())
cfg_fields = {f.name for f in dataclasses.fields(C.ConfigSnapshot)}
chk("F1.ConfigSnapshot_stage_models", "stage_models" in cfg_fields)
chk("C1.lang", "lang" in cfg_fields and C.ConfigSnapshot().lang == "zh")
chk("C1.stage_timeouts", "stage_timeouts" in cfg_fields)
chk("F2.max_model_calls_per_run", "max_model_calls_per_run" in cfg_fields, f"default={C.ConfigSnapshot().max_model_calls_per_run}")

# ---- F3 / F5 ----
chk("F3.MODEL_CALL_UNKNOWN_value", C.MODEL_CALL_UNKNOWN == "model_call_unknown", C.MODEL_CALL_UNKNOWN)
want = ("run_started","stage_started","stage_completed","model_call_requested","model_call_settled",
        "tool_call_started","tool_call_completed","stage_artifact_written","run_finished","run_persisted")
chk("F5.JOURNAL_EVENTS_10_exact", tuple(C.JOURNAL_EVENTS) == want, f"len={len(C.JOURNAL_EVENTS)}")

# ---- F4 ToolCallRecord ----
tcr = [f.name for f in dataclasses.fields(C.ToolCallRecord)]
want4 = ["tool_call_id","stage","tool","hypothesis_id","args_digest","result_sha256","output_bytes","truncated","elapsed_ms","status"]
chk("F4.ToolCallRecord_10_fields", tcr == want4, tcr)
hints = typing.get_type_hints(P.ToolPort.execute)
chk("F4.ToolPort.execute_returns_ToolCallRecord", hints.get("return") is C.ToolCallRecord, hints.get("return"))

# ---- F2 capacity behaviour ----
gw = MockModelGateway(max_model_calls_per_run=2)
def mk(rid, att=1, st="scout"):
    return C.ModelCallRequest(request_id=rid, attempt=att, operation_id=f"{rid}:a{att}", stage=st, messages=[{"role":"user","content":"x"}])
gw.complete(mk("q1")); gw.complete(mk("q2"))
try:
    gw.complete(mk("q3")); ok_reject = False
except RuntimeError:
    ok_reject = True
chk("F2.cap_rejects_3rd", ok_reject and len(gw.ledger) == 2 and gw.ledger[0].status == "SUCCEEDED")
gw0 = MockModelGateway(max_model_calls_per_run=0)
gw0.complete(mk("a")); gw0.complete(mk("b")); gw0.complete(mk("c"))
chk("F2.default_0_unlimited_current_behavior", gw0.call_count == 3, f"call_count={gw0.call_count} (0=unlimited)")

# ---- journal ----
with tempfile.TemporaryDirectory() as td:
    j = AnalysisRunJournal(td, "r1")
    try:
        j.append("bad_event", {}); bad_exc = False
    except ValueError:
        bad_exc = True
    chk("J.invalid_event_rejected", bad_exc)
    with mock.patch("adapters.analysis_journal.os.fsync") as mfs:
        j.append("model_call_requested", {"request_id":"r","attempt":1,"operation_id":"r:a1","stage":"scout"})
        chk("J.append_calls_fsync", mfs.called, mfs.call_count)
    j.append("tool_call_started", {"tool_call_id":"tc1","stage":"agent0","tool":"pitax"})
    j.close()
    st = AnalysisRunJournal.recover(td, "r1")
    rs_fields = {f.name for f in dataclasses.fields(ResumeState)}
    spec = {"run_id","journal_ref","completed_stages","model_calls","tool_calls"}
    chk("J.ResumeState_matches_R3_shape", rs_fields == spec, f"actual={sorted(rs_fields)}")
    chk("J.journal_ref_sha256", bool(st.journal_ref.get("sha256")), str(st.journal_ref.get("path",""))[-30:])
    chk("J.resume_model_calls_settled_flag", any(m.get("request_id")=="r" and m.get("settled") is False for m in st.model_calls), len(st.model_calls))
    chk("J.resume_tool_calls_completed_flag", any(t.get("tool_call_id")=="tc1" and t.get("completed") is False for t in st.tool_calls), len(st.tool_calls))
    v = AnalysisRunJournal.recover_view(td, "r1")
    chk("J.view_unknown", [x["operation_id"] for x in v.unknown_model_calls] == ["r:a1"])
    chk("J.view_interrupted", [x["tool_call_id"] for x in v.interrupted_tools] == ["tc1"])
    chk("J.view_run_persisted_false", v.run_persisted is False)
    j2 = AnalysisRunJournal(td, "r1")
    j2.append("run_persisted", {"persisted_at":"now"})
    j2.close()
    seqs = [json.loads(l)["seq"] for l in (Path(td)/"analysis_runs"/"r1"/"journal.jsonl").read_text().splitlines()]
    chk("J.reopen_seq_continues", seqs == sorted(set(seqs)), f"seqs={seqs}")
    v2 = AnalysisRunJournal.recover_view(td, "r1")
    chk("J.view_run_persisted_true", v2.run_persisted is True)

# ---- bridge ----
rows = []
b = EvidenceBridge("r1", lambda r: rows.append(r) or r)
b.write_run(summary="run")
b.write_run(summary="run")
chk("B.idempotent_in_bridge", len(rows) == 1)
chk("B.op_id_format", rows[0]["operation_id"] == "r1:analysis_run:RUN", rows[0]["operation_id"])
chk("B.stable_ids", make_stable_id("analysis_agent0_finding", content_hash="0123456789abcdefZZ") == "A0:0123456789abcdef"
    and make_stable_id("analysis_tool_call", stage="verify", seq="0001") == "TC:verify:0001")
try:
    b.write_verification("H1", parent_evidence_ids=["r1:analysis_hypothesis:H9"]); mp = False
except ValueError:
    mp = True
chk("B.missing_parent_raises", mp)

# ---- M11 four branches ----
def ch(d):
    ex = {k:v for k,v in d.items() if k not in ("summary","parent_evidence_ids")}
    return hashlib.sha256(C.canonical_json(ex).encode()).hexdigest()
with tempfile.TemporaryDirectory() as td:
    s = EvidenceStore(Path(td)/"ev.jsonl")
    it = {"operation_id":"op1","kind":"analysis_run","d":"A"}; it["content_sha256"] = ch(it)
    r1 = s.append(it); r2 = s.append(dict(it))
    chk("M11.same_hash_idempotent", r1["evidence_id"] == r2["evidence_id"])
    it2 = {"operation_id":"op1","kind":"analysis_run","d":"B"}; it2["content_sha256"] = ch(it2)
    try:
        s.append(it2); cf = False
    except EvidenceConflictError as e:
        cf = (e.operation_id=="op1" and e.kind=="analysis_run" and e.existing_sha256==it["content_sha256"] and e.incoming_sha256==it2["content_sha256"])
    chk("M11.diff_hash_conflict_fields", cf)
    try:
        s.append({"operation_id":"op1","kind":"analysis_run","d":"C"}); mh = False
    except ValueError:
        mh = True
    chk("M11.hit_missing_incoming_hash_rejected", mh)
with tempfile.TemporaryDirectory() as td:
    s = EvidenceStore(Path(td)/"ev.jsonl")
    r1 = s.append({"operation_id":"op2","kind":"analysis_run","d":"legacy"})
    it = {"operation_id":"op2","kind":"analysis_run","d":"new"}; it["content_sha256"] = ch(it)
    r2 = s.append(it)
    chk("M11.legacy_row_returns_existing", r1["evidence_id"] == r2["evidence_id"])
with tempfile.TemporaryDirectory() as td:
    s = EvidenceStore(Path(td)/"ev.jsonl")
    r = s.append({"operation_id":"op3","kind":"analysis_run","d":"first-no-hash"})
    chk("M11.first_write_no_hash_allowed(D-1)", "evidence_id" in r)

# ---- import direction ----
src = (ARENA/"agent/analysis/evidence_bridge.py").read_text(encoding="utf-8")
tree = ast.parse(src)
imps = []
for n in ast.walk(tree):
    if isinstance(n, ast.ImportFrom): imps.append(n.module or "")
    elif isinstance(n, ast.Import): imps += [a.name for a in n.names]
chk("IMP.evidence_bridge_no_evidence_store", not any("evidence_store" in m for m in imps), imps)

nfail = sum(1 for _,ok,_ in results if not ok)
print(f"\nPROBE TOTAL {len(results)} PASS {len(results)-nfail} FAIL {nfail}")
sys.exit(1 if nfail else 0)
