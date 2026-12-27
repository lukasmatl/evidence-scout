from code_scout.invariant.mining import mine_candidates
from code_scout.invariant.schema import parse_rules
from code_scout.invariant.snapshot import load_snapshot
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def fixture(path, n):
    create_workspace_config(path)
    source = """from api import save, valid, archive
def check(x):
    if not valid(x): raise ValueError
def bad(x):
    save()
    save(x)
def bad_archive(x):
    archive(x)
def uncertain(x):
    archive()
    save()
"""
    for i in range(n):
        guard = "check(x)" if i % 2 else "if not valid(x): return"
        source += f"""def f{i}(x):
    {guard}
    if x: save(x)
    else: save(x)
def other{i}(x):
    {guard}
    archive(x)
"""
    (path / "a.py").write_text(source)
    (path / "broken.py").write_text("!")
    snapshot = scan_workspace(str(path), extractor="package_metadata").snapshot_id
    return load_snapshot(str(path), snapshot)


def test_threshold_and_ties(tmp_path):
    inventory = fixture(tmp_path, 4)
    result = mine_candidates(inventory)
    assert result == mine_candidates(inventory)
    rules = parse_rules(dict(version=1, rules=[item["rule"] for item in result]))
    assert [r.sink.symbol for r in rules] == ["api.archive", "api.save"]
    for item in result:
        assert item["counts"] == dict(supported=4, bypass=1, unknown=1)
        assert item["excluded"] == 1
        assert item["rule"]["requires"] == [dict(symbol="api.valid", argument=0)]


def test_three_of_four(tmp_path):
    assert mine_candidates(fixture(tmp_path, 3)) == []
