import json

from ai_factory.initialization.init_plan import plan_init
from ai_factory.utils.scope import digest, identity, path_binding
from ai_factory.utils.serialization import encode

from ..cli.test_cli import run
from .test_design import FIXTURES, image, setup


def reviewed_setup(tmp_path):
    root, values, expected = setup(tmp_path)
    reviewed = root / "reviewed.json"
    reviewed.write_bytes(encode(expected))
    values.update(design=str(reviewed), destination="center")
    return root, values, expected


def test_init_baseline(tmp_path):
    root, values, reviewed = reviewed_setup(tmp_path)
    before = image(root)
    diagnostics, plan = plan_init(values)
    assert not diagnostics
    assert image(root) == before
    assert not (root / "center").exists()
    raw = json.loads((FIXTURES / "raw.json").read_text())
    expected = json.loads(raw["init-plan"]["stdout"])["plan"]
    expected["workspace"] = dict(
        pathSha256=path_binding(root), directory=list(identity(root.stat()))
    )
    expected["inputs"].update(reviewed["design"]["inputs"])
    expected["inputs"]["reviewedDesign"] = digest((root / "reviewed.json").read_bytes())
    for file in expected["files"]:
        if file["path"] == "design.json":
            saved = json.loads(file["content"])
            saved["design"] = reviewed["design"]
            file["content"] = encode(saved).decode()
            file["sha256"] = digest(file["content"])
    expected["git"] = {"files": [], "directories": []}
    expected["writeSet"] = [
        row for row in expected["writeSet"] if row["path"].split("/")[0] != ".git"
    ]
    hashes = {f["path"]: f["sha256"] for f in expected["files"]}
    for row in expected["writeSet"]:
        if row["action"] == "create":
            row["mode"] = 0o644
            if row["path"] in hashes:
                row["sha256"] = hashes[row["path"]]
        else:
            row["mode"] = 0o700 if row["path"] == "." else 0o755
    del expected["sha256"]
    expected["sha256"] = digest(encode(expected))
    assert plan == expected
    args = raw["init-plan"]["argv"]
    args = ["reviewed.json" if arg == "design.json" else arg for arg in args]
    if "--destination" in args:
        index = args.index("--destination")
        del args[index:index + 2]
    del values["destination"]
    _, plan = plan_init(values)
    result = run(args, root)
    assert result.returncode == 0, result.stdout
    output = json.loads(result.stdout)
    assert output["plan"] == plan
    assert output["writeSet"] == []
    assert image(root) == before


def test_init_occupied_and_overlapping(tmp_path):
    root, values, _ = reviewed_setup(tmp_path)
    (root / "center").mkdir()
    diagnostics, plan = plan_init(values)
    assert plan is None
    assert diagnostics[0]["code"] == "init-destination-occupied"
    values["destination"] = "checkout"
    diagnostics, plan = plan_init(values)
    assert plan is None
    assert diagnostics[0]["code"] == "destination-overlaps-scope"


def test_init_rejects_stale_review(tmp_path):
    root, values, reviewed = reviewed_setup(tmp_path)
    reviewed["design"]["deliveryGates"]["execution"] = "enabled"
    (root / "reviewed.json").write_bytes(encode(reviewed))
    diagnostics, plan = plan_init(values)
    assert plan is None
    assert diagnostics[0]["code"] == "stale-reviewed-design"
    (root / "mapping.json").write_bytes((root / "mapping.json").read_bytes() + b"\n")
    diagnostics, plan = plan_init(values)
    assert plan is None
    assert diagnostics[0]["code"] == "stale-design-input"


def test_init_rejects_evidence_drift(tmp_path):
    root, values, _ = reviewed_setup(tmp_path)
    (root / "checkout" / "README.md").write_text("Changed evidence")
    diagnostics, plan = plan_init(values)
    assert plan is None
    assert diagnostics[0]["code"] == "assessment-evidence-changed"


def test_default_center(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root, values, _ = reviewed_setup(tmp_path)
    del values["destination"]
    diagnostics, plan = plan_init(values)
    assert not diagnostics
    assert plan["destination"] == ".evidence-scout/factory"
    (root / ".evidence-scout").symlink_to(root)
    assert plan_init(values)[1] is None


def test_checkout_mapping_and_freshness(tmp_path, monkeypatch):
    from ai_factory.planning.design import plan_design

    monkeypatch.setenv("HOME", str(tmp_path))
    workspace, values, envelope = setup(tmp_path)
    root = workspace / "checkout"
    values["workspace"] = str(root)
    mapping = workspace / "mapping.json"
    data = json.loads(mapping.read_bytes())
    data["repositories"][0]["path"] = "."
    mapping.write_bytes(encode(data))
    diagnostics, design = plan_design(values)
    assert not diagnostics
    reviewed = workspace / "reviewed.json"
    envelope.update(design)
    reviewed.write_bytes(encode(envelope))
    values["design"] = str(reviewed)
    managed = root / ".evidence-scout/factory"
    assert plan_init(values)[1]["destination"] == ".evidence-scout/factory"
    values["destination"] = "center"
    values["workspace"] = str(workspace)
    data["repositories"][0]["path"] = "checkout"
    mapping.write_bytes(encode(data))
    _, design = plan_design(values)
    envelope.update(design)
    reviewed.write_bytes(encode(envelope))
    managed.mkdir(parents=True)
    (managed / "README.md").write_text("private")
    assert not plan_init(values)[0]
    (root / "README.md").write_text("changed")
    assert plan_init(values)[0][0]["code"] == "assessment-evidence-changed"
