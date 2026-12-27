import base64
import json
from pathlib import Path

from ai_factory.planning.design import plan_design
from ai_factory.utils.scope import digest, path_binding
from ai_factory.utils.serialization import encode

FIXTURES = Path(__file__).parents[1] / "fixtures" / "baseline"


def setup(tmp_path):
    root = tmp_path.resolve()
    raw = json.loads((FIXTURES / "raw.json").read_text())
    images = json.loads((FIXTURES / "images.json").read_text())["fresh-inputs"]
    for name, image in images.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(image["bytes"]))
    assessment = json.loads(raw["assess"]["stdout"])
    scope = assessment["assessment"]["repositories"][0]["scope"]
    checkout = root / "checkout"
    scope["pathBinding"] = path_binding(checkout)
    info = checkout.stat()
    scope["directory"] = [info.st_dev, info.st_ino]
    path = root / "assessment.json"
    path.write_bytes(encode(assessment))
    values = dict(
        workspace=str(root),
        **{
            label: str(root / f"{label}.json")
            for label in ("assessment", "mapping", "selection")
        },
    )
    expected = json.loads(raw["design"]["stdout"])
    expected["design"]["inputs"]["assessment"] = digest(path.read_bytes())
    expected["design"]["inputs"]["scope"]["web"] = digest(encode(scope))
    return root, values, expected


def image(root):
    return {
        str(p.relative_to(root)): (
            p.read_bytes(),
            p.stat().st_mode,
            p.stat().st_mtime_ns,
        )
        for p in root.rglob("*")
        if p.is_file()
    }


def test_design_baseline(tmp_path):
    root, values, expected = setup(tmp_path)
    before = image(root)
    diagnostics, result = plan_design(values)
    assert diagnostics == []
    assert result == {key: expected[key] for key in ("design", "selectionMethods")}
    assert image(root) == before


def test_saved_reuse_and_coverage(tmp_path):
    root, values, expected = setup(tmp_path)
    diagnostics, result = plan_design(values)
    assert not diagnostics
    saved = root / "saved.json"
    saved.write_bytes(encode(dict(expected, **result)))
    values["saved"] = str(saved)
    selection = root / "selection.json"
    selection.write_bytes(
        encode(
            dict(
                version=1,
                repositories=[
                    dict(
                        id="web", include=["mobile"], defer={"browser": "Owner review"}
                    )
                ],
            )
        )
    )
    diagnostics, result = plan_design(values)
    assert not diagnostics
    repo = result["design"]["repositories"][0]
    assert next(c for c in repo["choices"] if c["id"] == "mobile")["blocked"]
    assert result["design"]["unchangedReferences"]
    assert result["design"]["proposalDelta"]["choices"]
    guide = root / "checkout" / "GUIDE.md"
    guide.write_bytes(guide.read_bytes() + b"\nChanged\n")
    diagnostics, result = plan_design(values)
    assert not result
    assert diagnostics[0]["code"] == "stale-reuse"


def test_mapping_and_scope_rejection(tmp_path):
    root, values, _ = setup(tmp_path)
    mapping = root / "mapping.json"
    original = mapping.read_bytes()
    mapping.write_bytes(
        encode(
            dict(
                version=1,
                workspaceId="fixture",
                repositories=[dict(id="web", path=".")],
            )
        )
    )
    diagnostics, result = plan_design(values)
    assert not result
    assert diagnostics[0]["code"] == "out-of-scope-root"
    mapping.write_bytes(original)
    assessment = root / "assessment.json"
    envelope = json.loads(assessment.read_bytes())
    envelope["assessment"]["repositories"][0]["scope"]["directory"] = [0, 0]
    assessment.write_bytes(encode(envelope))
    diagnostics, result = plan_design(values)
    assert not result
    assert diagnostics[0]["code"] == "assessment-scope-changed"


def test_reuse_excluded_source(tmp_path):
    root, values, _ = setup(tmp_path)
    assessment = root / "assessment.json"
    envelope = json.loads(assessment.read_bytes())
    envelope["assessment"]["repositories"][0]["scope"]["exclusions"] = ["GUIDE.md"]
    assessment.write_bytes(encode(envelope))
    before = image(root)
    diagnostics, result = plan_design(values)
    assert not result
    assert diagnostics[0]["code"] == "unsafe-reuse"
    assert image(root) == before
