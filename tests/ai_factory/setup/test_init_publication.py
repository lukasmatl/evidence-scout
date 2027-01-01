import json
import shutil
from pathlib import Path

import pytest

from ai_factory.initialization.init_plan import plan_init
from ai_factory.utils.scope import digest, identity, path_binding
from ai_factory.utils.serialization import encode

from ..cli.test_cli import run
from .test_design import image
from .test_init_plan import reviewed_setup


@pytest.fixture(params=[False, True, "standalone", "multi"])
def approved(tmp_path, monkeypatch, request):
    root, values, _ = reviewed_setup(tmp_path)
    values.pop("destination")
    if request.param == "multi":
        source = root / "service"
        shutil.copytree(root / "checkout", source)
        for label in ("assessment", "mapping", "selection"):
            path = Path(values[label])
            document = json.loads(path.read_bytes())
            rows = document.get("assessment", document)["repositories"]
            row = dict(rows[0], id="service")
            if label == "mapping":
                row["path"] = "service"
            if label == "assessment":
                row["scope"] = dict(
                    row["scope"],
                    directory=list(identity(source.stat())),
                    pathBinding=path_binding(source),
                )
            rows.append(row)
            path.write_bytes(encode(document))

    if request.param in ("standalone", "multi"):
        from ai_factory.planning.design import plan_design

        envelope = json.loads((root / "reviewed.json").read_bytes())
        if request.param == "standalone":
            mapping = root / "mapping.json"
            data = json.loads(mapping.read_bytes())
            data["repositories"][0]["path"] = "."
            mapping.write_bytes(encode(data))
            root = root / "checkout"
            values["workspace"] = str(root)
        diagnostics, design = plan_design(values)
        assert not diagnostics
        envelope.update(design)
        Path(values["design"]).write_bytes(encode(envelope))
    monkeypatch.setenv("HOME", str(root))
    if request.param == "standalone":
        root.parent.chmod(0o555)
        request.addfinalizer(lambda: root.parent.chmod(0o700))
    elif request.param is True:
        values["behavior-sample"] = True
    tools = root / ".evidence-scout"
    tools.mkdir(exist_ok=True)
    (tools / "other").write_text("keep")
    before = image(root)
    diagnostics, plan = plan_init(values)
    assert image(root) == before
    assert ("behaviorSample" in plan["inputs"]) == (request.param is True)
    assert any(f["path"].startswith("behavior-sample/") for f in plan["files"]) == (
        request.param is True
    )
    assert not diagnostics
    envelope = dict(schemaVersion=1, command="init plan", exitCode=0, plan=plan)
    approval = {
        name: plan[name]
        for name in ("workspace", "workspaceId", "destination", "inputs", "writeSet")
    }
    approval.update(
        version=1,
        issuer="fixture-owner",
        operation="init apply",
        planSha256=plan["sha256"],
        expiresAt=2**53 - 1,
        documents={name: values[name] for name in ("assessment", "mapping", "design")},
    )
    (root / "plan.json").write_bytes(encode(envelope))
    (root / "approval.json").write_bytes(encode(approval))

    def invoke(phase="apply", run_id=None, code=0):
        args = [
            "init",
            phase,
            "--plan",
            "plan.json",
            "--approval",
            "approval.json",
            "--json",
        ]
        if phase == "recover":
            args += ["--run-id", run_id or plan["sha256"]]
        result = run(args, root)
        print(args, "exit", result.returncode)
        assert result.returncode == code, result.stdout + result.stderr
        return json.loads(result.stdout)

    return root, plan, invoke


def assert_tree(root, plan):
    expected = {row["path"]: row for row in plan["writeSet"]}
    paths = {".": root}
    paths.update({p.relative_to(root).as_posix(): p for p in root.rglob("*") if not p.relative_to(root).parts[0].startswith(".factory-init-")})
    assert paths.keys() == expected.keys()
    for name, path in paths.items():
        row = expected[name]
        assert path.stat().st_mode & 0o777 == row["mode"]
        if row["action"] == "create":
            assert digest(path.read_bytes()) == row["sha256"]
        else:
            assert path.is_dir()


def test_apply_repeat(approved):
    root, plan, invoke = approved
    before = (
        root / "checkout/README.md"
        if (root / "checkout").exists()
        else root / "README.md"
    ).read_bytes()
    sources = {p: image(p) for p in (root / "checkout", root / "service") if p.exists()}
    result = invoke()
    assert result["diagnostics"] == []
    assert result["publication"]["outcome"] == "published"
    assert result["writeSet"] == plan["writeSet"]
    assert_tree(root / plan["destination"], plan)
    published = image(root / plan["destination"])
    result = invoke()
    assert result["publication"]["outcome"] == "already-published"
    assert result["writeSet"] == []
    assert all(image(p) == snapshot for p, snapshot in sources.items())
    assert list(root.rglob(".evidence-scout/factory")) == [root / plan["destination"]]
    assert image(root / plan["destination"]) == published
    assert (
        root / "checkout/README.md"
        if (root / "checkout").exists()
        else root / "README.md"
    ).read_bytes() == before
    assert (root / ".evidence-scout/other").read_text() == "keep"


@pytest.mark.parametrize(
    "point", ["after-journal", "before-publish", "during-publish", "after-publish"]
)
def test_cli_recovery(approved, monkeypatch, point):
    root, plan, invoke = approved
    before = (
        root / "checkout/README.md"
        if (root / "checkout").exists()
        else root / "README.md"
    ).read_bytes()
    monkeypatch.setenv("FACTORY_FIXTURE_INIT_INTERRUPT", point)
    result = invoke(code=5)
    assert result["diagnostics"][0]["code"] == "init-interrupted"
    assert result["publication"]["runId"] == plan["sha256"]
    monkeypatch.delenv("FACTORY_FIXTURE_INIT_INTERRUPT")
    assert (
        invoke("recover", "wrong", code=3)["diagnostics"][0]["code"]
        == "unknown-init-run"
    )
    assert invoke(code=5)["diagnostics"][0]["code"] == "init-recovery-required"
    ledger = root / plan["destination"] / (".factory-init-" + plan["sha256"])
    if point == "after-journal":
        partial = ledger / "stage-fixture-partial"
        partial.mkdir()
        (partial / "owner.txt").write_text("owner")
        link = ledger / "stage-substituted"
        link.symlink_to(root / "checkout", target_is_directory=True)
        assert invoke("recover", code=2)["diagnostics"][0]["code"] == "unsafe-root"
        link.unlink()
    if point == "before-publish":
        target = root / plan["destination"]
        assert target.is_dir()
        owner = target / "owner.txt"
        owner.write_text("owner")
        assert (
            invoke("recover", code=2)["diagnostics"][0]["code"]
            == "init-destination-occupied"
        )
        assert owner.read_text() == "owner"
        owner.unlink()
        assert ledger.is_dir()
    if point == "during-publish":
        leaf = next(p for p in (root / plan["destination"]).rglob("*") if p.is_file() and ledger not in p.parents)
        prepared = ledger / (
            "leaf-" + digest(leaf.relative_to(root / plan["destination"]).as_posix())
        )
        import os

        os.link(leaf, prepared)
        content = leaf.read_bytes()
        inode = leaf.stat().st_ino
        leaf.write_text("owner edit")
        assert (
            invoke("recover", code=5)["diagnostics"][0]["code"]
            == "publication-file-conflict"
        )
        assert leaf.read_text() == "owner edit"
        leaf.write_bytes(content)
    if point == "after-publish":
        owner = root / plan["destination"] / "owner.txt"
        owner.write_text("owner")
        assert invoke("recover", code=5)["diagnostics"][0]["code"] == "init-drift"
        assert owner.read_text() == "owner"
        owner.unlink()
    result = invoke("recover")
    assert result["publication"]["outcome"] == (
        "published"
        if point in ("after-journal", "before-publish")
        else "already-published"
    )
    assert_tree(root / plan["destination"], plan)
    assert invoke()["publication"]["outcome"] == "already-published"
    assert (
        root / "checkout/README.md"
        if (root / "checkout").exists()
        else root / "README.md"
    ).read_bytes() == before
    assert (root / ".evidence-scout/other").read_text() == "keep"
    if point == "after-journal":
        assert (partial / "owner.txt").read_text() == "owner"
    if point == "during-publish":
        assert not prepared.exists()
        assert leaf.stat().st_ino == inode
        assert leaf.stat().st_nlink == 1


def test_occupied_and_stale(approved):
    root, plan, invoke = approved
    center = root / plan["destination"]
    center.mkdir()
    owner = center / "README.md"
    owner.write_text("customized")
    before = image(center)
    assert invoke(code=2)["diagnostics"][0]["code"] == "init-destination-occupied"
    assert image(center) == before
    (
        root / ("checkout" if (root / "checkout").exists() else ".") / "README.md"
    ).write_text("changed")
    assert invoke(code=3)["diagnostics"][0]["code"] == "assessment-evidence-changed"
    assert image(center) == before


def test_stale_write_set(approved):
    root, plan, invoke = approved
    approval = json.loads((root / "approval.json").read_bytes())
    approval["writeSet"].pop()
    (root / "approval.json").write_bytes(encode(approval))
    assert invoke(code=2)["diagnostics"][0]["code"] == "init-approval-write-set"
    assert not (root / plan["destination"]).exists()


def test_customized_sample(approved):
    root, plan, invoke = approved
    invoke()
    path = (
        root
        / plan["destination"]
        / (
            "behavior-sample/behavior.toml"
            if "behaviorSample" in plan["inputs"]
            else "FACTORY.md"
        )
    )
    path.write_text("owner customization")
    before = image(root / plan["destination"])
    assert invoke(code=5)["diagnostics"][0]["code"] == "init-drift"
    assert image(root / plan["destination"]) == before


def test_empty_default_center_after_preview(approved):
    root, plan, invoke = approved
    center = root / plan["destination"]
    center.mkdir(mode=0o700)
    original = center.stat().st_ino
    invoke()
    assert center.stat().st_ino == original
    assert not (center / ".git").exists()
    assert_tree(center, plan)


def test_owner_review(tmp_path, monkeypatch):
    import io
    import sys

    from ai_factory.initialization.owner import approve

    root, values, _ = reviewed_setup(tmp_path)
    values.pop("destination")
    monkeypatch.chdir(root)
    diagnostics, plan = plan_init(values)
    assert not diagnostics
    envelope = dict(schemaVersion=1, command="init plan", exitCode=0, plan=plan)
    (root / "plan.json").write_bytes(encode(envelope))
    terminal = io.StringIO("approve\n")
    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    assert not approve(dict(values, plan="plan.json", output="approval.json"))
    result = run(
        [
            "init",
            "apply",
            "--plan",
            "plan.json",
            "--approval",
            "approval.json",
            "--json",
        ],
        root,
    )
    assert result.returncode == 0, result.stdout
    assert_tree(root / plan["destination"], plan)


def test_direct_init_archive(approved, monkeypatch):
    root, plan, _ = approved
    inputs = json.loads((root / "approval.json").read_bytes())["documents"]
    args = ["init", "--json"]
    sample = "behaviorSample" in plan["inputs"]
    if sample or not all(Path(path).parent == root for path in inputs.values()):
        for name, path in inputs.items():
            args.extend(["--" + name, path])
    if sample:
        args.append("--behavior-sample")
        monkeypatch.setenv("FACTORY_FIXTURE_INIT_INTERRUPT", "during-publish")
        interrupted = run(args, root)
        assert interrupted.returncode == 5, interrupted.stdout
        monkeypatch.delenv("FACTORY_FIXTURE_INIT_INTERRUPT")
        args.insert(1, "recover")
        args.extend(["--run-id", json.loads(interrupted.stdout)["publication"]["runId"]])
    result = run(args, root)
    assert result.returncode == 0, result.stdout + result.stderr
    archive = root / ".evidence-scout/factory/init"
    for name, path in inputs.items():
        filename = "reviewed" if name == "design" else name
        assert (archive / f"{filename}.json").read_bytes() == Path(path).read_bytes()
    assert json.loads((archive / "plan.json").read_bytes())["plan"] == plan
    assert not (archive / "approval.json").exists()
