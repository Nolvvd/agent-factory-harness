import json
import subprocess

from week_2_harness import factory


def test_build_and_change_make_bot_commits_naming_issue_and_run(tmp_path):
    mold = tmp_path / "m.json"
    mold.write_text(json.dumps({"rules": []}))
    a = factory.build_product(product_id="p1", client="Larkspur Pantry", kind="new_product", order_id="o-1",
                              run_id="run-A", version="1.0.0", engine="generic", mold_path=mold,
                              request_text="Build the desk", virtual_now="2026-12-19T09:00:00Z")
    b = factory.build_product(product_id="p1", client="Larkspur Pantry", kind="change", order_id="o-2",
                              run_id="run-A", version="1.1.0", engine="generic", mold_path=mold,
                              request_text="New cut-off", virtual_now="2026-12-19T10:00:00Z")
    repo = tmp_path / "products" / "larkspur-pantry"
    log = subprocess.run(["git", "log", "--format=%an|%s"], cwd=repo, capture_output=True, text=True).stdout
    assert "Nole AI Factory Bot|1.1.0: Change 1.1.0: order o-2 (#2, run run-A)" in log
    assert "(#1, run run-A)" in log and a["issue"] == 1 and b["issue"] == 2 and not b["pushed"]
    assert (repo / "issues" / "2.md").exists() and (repo / "app" / "generic_app.py").exists()
    assert "| 1.1.0 | o-2 | #2 | run-A |" in (repo / "RELEASES.md").read_text()
