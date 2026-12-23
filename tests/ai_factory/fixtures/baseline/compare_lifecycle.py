"""Summarize disposable lifecycle captures for a cutover review."""

import argparse
import base64
import hashlib
import json
from pathlib import Path


def load(directory, name):
    return json.loads((directory / (name + ".json")).read_text())


def report(directory):
    raw = load(directory, "raw")
    reports = {}
    for name, stream in raw.items():
        try:
            value = json.loads(stream["stdout"])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "writeSet" in value:
            reports[name] = value
    return reports


def rows(values):
    return {row["path"]: row for row in values}


def difference(left, right):
    return {
        "typescriptOnly": sorted(left.keys() - right.keys()),
        "pythonOnly": sorted(right.keys() - left.keys()),
        "different": sorted(
            k for k in left.keys() & right.keys() if left[k] != right[k]
        ),
    }


def verify_capture(reports, images):
    """Check approved file images and observed writes within one runtime."""

    def check_image(files, path, expected):
        if expected is None:
            assert path not in files, path
            return
        actual = files[path]
        if "mode" in expected:
            assert actual["mode"] == expected["mode"], path
        assert (
            hashlib.sha256(base64.b64decode(actual["bytes"])).hexdigest()
            == expected["sha256"]
        ), path

    for phase, plan_field, observation, image in (
        ("init", "writeSet", "init-interrupted", "fresh-center"),
        ("equip", "proposedWrites", "equip-recover", "equipped-center"),
    ):
        plan = reports[phase + "-plan"]["plan"]
        approved = rows(plan[plan_field] + plan.get("directories", []))
        observed = rows(reports[observation]["writeSet"])
        assert approved == observed, phase
        for path, row in approved.items():
            if row["action"] == "create":
                check_image(images[image], path, row)
        assert reports[phase + "-repeat"]["writeSet"] == []
        expected_files = {
            path for path, row in approved.items() if row["action"] == "create"
        }
        public_files = {
            path for path in images[image] if not path.startswith(".factory-")
        }
        if phase == "init":
            assert public_files == expected_files
        else:
            prior = images["customized-before-equip"]
            assert public_files - set(prior) == expected_files
            assert all(images[image][path] == old for path, old in prior.items())

    before = images["equipped-center"]
    for name in ("update", "rollback-update", "remove", "rollback-remove"):
        preview = reports[name + "-qualified-plan"]
        assert preview["writeSet"] == []
        changes = rows(preview["plan"]["changes"])
        after = images[name + "-qualified-after"]
        if name == "update":
            observed = rows(
                reports[name + "-qualified-interrupted"]["writeSet"]
                + reports[name + "-qualified-resume"]["writeSet"]
            )
        else:
            observed = rows(reports[name + "-qualified-apply"]["writeSet"])
        assert observed.keys() == changes.keys() | set(preview["plan"]["directories"])
        for path, row in changes.items():
            check_image(before, path, row["before"])
            check_image(after, path, row["after"])
            if row["after"] is not None:
                assert observed[path]["sha256"] == row["after"]["sha256"]
            else:
                assert observed[path]["action"] == "delete"
        changed = {
            path
            for path in before.keys() | after.keys()
            if not path.startswith(".factory-") and before.get(path) != after.get(path)
        }
        assert changed == changes.keys(), name
        before = after

    reverse = reports["equip-reverse"]
    before = images["customized-center"]
    after = images["reversed-center"]
    if reverse["exitCode"] == 0:
        files = {path for path in before if path.startswith("skills/")}
        assert files == {
            row["path"] for row in reverse["writeSet"] if row["action"] == "delete"
        }
        assert not any(path.startswith("skills/") for path in after)
        assert all(
            after[path] == image
            for path, image in before.items()
            if not path.startswith(("skills/", ".factory-"))
        )
    else:
        assert reverse["exitCode"] == 5
        assert reverse["writeSet"] == []
        assert after == before


def compare(typescript, python):
    ts_norm, py_norm = (load(path, "normalized") for path in (typescript, python))
    ts, py = (report(path) for path in (typescript, python))
    ts_images, py_images = (load(path, "images") for path in (typescript, python))
    verify_capture(ts, ts_images)
    verify_capture(py, py_images)
    results = {"contracts": {}, "writes": {}, "images": {}}
    for name in sorted(ts_norm.keys() | py_norm.keys()):
        if ts_norm.get(name) != py_norm.get(name):
            results["contracts"][name] = [ts_norm.get(name), py_norm.get(name)]
    for name in sorted(ts.keys() & py.keys()):
        left, right = ts[name], py[name]
        for field, a, b in (
            ("writeSet", left["writeSet"], right["writeSet"]),
            *(
                (
                    "plan/" + field,
                    left.get("plan", {}).get(field, []),
                    right.get("plan", {}).get(field, []),
                )
                for field in ("writeSet", "proposedWrites", "changes", "directories")
                if field != "directories" or name.startswith("equip")
            ),
        ):
            diff = difference(rows(a), rows(b))
            if any(diff.values()):
                results["writes"][name + "/" + field] = diff
    for name in sorted(ts_images.keys() & py_images.keys()):
        diff = difference(ts_images[name], py_images[name])
        if any(diff.values()):
            results["images"][name] = diff
        for images in (ts_images, py_images):
            if "owner.txt" in images[name]:
                owner = images[name]["owner.txt"]
                assert owner["mode"] == 0o640
                assert base64.b64decode(owner["bytes"]) == b"Owner notes\n"
    for images in (ts_images, py_images):
        assert images["repository-before"] == images["repository-after"]
    if (python / "cutover.json").exists():
        cutover = load(python, "cutover")
        assert cutover["workspaceUnchanged"] is True
        assert cutover["pythonHelpExit"] == cutover["typescriptHelpExit"] == 0
        assert (
            cutover["pythonStatus"]["exit"] == cutover["typescriptStatus"]["exit"] == 5
        )
    results["captureSha256"] = {
        label: {
            name: hashlib.sha256((path / name).read_bytes()).hexdigest()
            for name in (
                "raw.json",
                "normalized.json",
                "images.json",
                "runtime.json",
                "cutover.json",
            )
            if (path / name).exists()
        }
        for label, path in (("typescript", typescript), ("python", python))
    }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("typescript", type=Path)
    parser.add_argument("python", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.typescript, args.python), indent=2))
