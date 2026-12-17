import json

from week_2_harness.mold import build_mold, write_conversation

POLICY = '=== returns ===\n' + json.dumps({"page": {"text":
    "R1 Return window. Unused items returned within 30 days of delivery get a full refund.\n"
    "R5 Shipping. Otherwise an $8 label fee is deducted once per return.\n"
    "R10 Approval. Any single refund above $250 waits for approval."}})


def test_mold_reads_rules_and_numbers_and_marks_defaults(tmp_path):
    (tmp_path / "policy_v1.txt").write_text(POLICY, encoding="utf-8")
    (tmp_path / "answers.json").write_text(json.dumps([
        {"persona_id": "p-ivy", "question": "q1",
         "answer": "R7 Incomplete returns. An item returned without parts gets a 15% deduction on that item. Mail a@b.com"},
        {"persona_id": "p-sam", "question": "q2", "answer": "Ask me about our systems."},
    ]), encoding="utf-8")
    m = build_mold(tmp_path, "prod-1", "Client", "run-1")
    assert [r["id"] for r in m["rules"]] == ["R1", "R5", "R7", "R10"]
    assert m["numbers"]["approval_limit"] == {"value": "250.00", "default": False,
                                              "source": "R10 (policy page)", "said": "above $250"}
    assert m["numbers"]["incomplete_deduction"]["source"].startswith("R7 (answer #1")
    assert m["numbers"]["late_window_days"]["default"] is True      # nobody said it: marked
    assert "late_window_days" in m["defaults"]
    assert len(m["people"]) == 1 and "[email]" in m["people"][0]["answer"]   # brush-off dropped, email masked
    path = write_conversation(tmp_path, "run-1", tmp_path / "conversations")
    assert "a@b.com" not in path.read_text(encoding="utf-8")
