import json

import pytest

from code_scout.invariant.report import citation, report
from code_scout.invariant.schema import Call, Rule
from code_scout.invariant.snapshot import load_snapshot
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def test_report(tmp_path):
    create_workspace_config(tmp_path)
    (tmp_path / "a.py").write_text("""from api import save, valid, safe
def f(x):
    if not valid(x): raise ValueError
    if not safe(x): raise ValueError
    save(x)
def g(x):
    save(x)
    save()
""")
    (tmp_path / "bad.py").write_text("!")
    workspace = str(tmp_path)
    snapshot = scan_workspace(workspace, extractor="package_metadata").snapshot_id
    rule = Rule(
        "a", (".",), Call("api.save", 0), (Call("api.valid", 0), Call("api.safe", 0))
    )
    empty = Rule("b", (".",), Call("api.other", 0), rule.requires)
    raw = report(workspace, snapshot, (rule, empty))
    assert raw == report(workspace, snapshot, (empty, rule))
    first, last = json.loads(raw)["summaries"]
    assert first["counts"] == dict(supported=1, bypass=1, unknown=1)
    assert first["incomplete"] and last["no_sites"]
    with pytest.raises(ValueError):
        citation(load_snapshot(workspace, snapshot), "a.py", (1, 0, 99, 0))


def test_helper_report(tmp_path):
    create_workspace_config(tmp_path)
    (tmp_path / "a.py").write_text("""from api import save, valid
def check(x):
    if not valid(x): raise ValueError
def f(x):
    check(x)
    save(x)
    save(x)
""")
    workspace = str(tmp_path)
    snapshot = scan_workspace(workspace, extractor="package_metadata").snapshot_id
    rule = Rule("a", (".",), Call("api.save", 0), (Call("api.valid", 0),))
    result = json.loads(report(workspace, snapshot, (rule,)))
    assert result["summaries"][0]["expansions"] == 2
    assert result["records"][0]["verdict"] == "supported"
    inventory = load_snapshot(workspace, snapshot)
    inventory.retained["a.py"] = b"changed"
    with pytest.raises(ValueError):
        citation(inventory, "a.py", (1, 0, 1, 1))
