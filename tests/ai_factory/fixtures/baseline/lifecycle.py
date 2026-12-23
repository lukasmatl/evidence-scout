"""Extended setup qualification, using independent approvals in each runtime."""

import base64
import hashlib
import json
import shutil
import subprocess


def maintenance(
    root, center, scope, call, sign, save, snapshot, images, expires, python, pending
):
    save(
        root / "selection.json",
        {
            "version": 1,
            "repositories": [
                {
                    "id": "web",
                    "exclude": ["architecture"],
                    "include": ["integration"],
                    "runbooks": {
                        "integration": {
                            "command": "fixture-check",
                            "timeoutSeconds": 1,
                            "prerequisites": "Fixture inputs",
                            "expected": "Assertions pass",
                            "cleanup": "Dispose the fixture",
                        }
                    },
                }
            ],
        },
    )

    def operation(name, target=None):
        args = [*scope, name] + ([target] if target else [])
        label = (
            name
            if name != "rollback"
            else "rollback-" + ("update" if target == update_id else "remove")
        )
        before = snapshot(center)
        preview = call(
            label + "-qualified-plan",
            *args,
            "--plan",
            *(["--bundle", "bundle.json"] if name == "update" else []),
        )
        assert preview["exitCode"] == 0, preview
        assert snapshot(center) == before
        plan_file = root / "maintenance.json"
        save(plan_file, preview)
        run_id = hashlib.sha256(plan_file.read_bytes()).hexdigest()
        claims = dict(
            version=1,
            issuer="fixture-owner",
            operation=name + " apply",
            planSha256=run_id,
            expiresAt=expires,
        )
        claims.update(bundle="bundle.json") if name == "update" else claims.update(
            target=target
        )
        sign("maintenance-approval.json", claims)
        apply = [
            *args,
            "--apply",
            "maintenance.json",
            "--approval",
            "maintenance-approval.json",
        ]
        if name == "update":
            result = call(
                label + "-qualified-interrupted",
                *apply,
                extra={
                    "FACTORY_FIXTURE_UPDATE_INTERRUPT": "between-writes"
                    if python
                    else "after-write"
                },
            )
            assert result["exitCode"] == 5, result
            assert call("update-qualified-pending", *scope, "status")["exitCode"] == 5
            cutover.update(pending() or {})
            result = call(
                label + "-qualified-resume",
                *args,
                "--resume",
                run_id,
                "--approval",
                "maintenance-approval.json",
            )
        else:
            result = call(label + "-qualified-apply", *apply)
        assert result["exitCode"] == 0, result
        after = snapshot(center)
        for row in preview["plan"]["changes"]:
            for state, files in (("before", before), ("after", after)):
                expected = row[state]
                actual = files.get(row["path"])
                if expected is None:
                    assert actual is None, row
                else:
                    assert actual["mode"] == expected["mode"], row
                    assert (
                        hashlib.sha256(base64.b64decode(actual["bytes"])).hexdigest()
                        == expected["sha256"]
                    ), row
        assert after["owner.txt"] == before["owner.txt"]
        images[label + "-qualified-after"] = after
        return run_id

    cutover = {}
    update_id = operation("update")
    operation("rollback", update_id)
    operation("rollback", operation("remove", "factory-story"))
    return cutover


def restore_path(root, copied, python_factory, env, snapshot):
    if not python_factory:
        return
    bin_dir = root.parent / "bin"
    previous = bin_dir / "factory"
    previous.symlink_to(copied / "apps/cli/dist/index.js")
    before = snapshot(root)
    selected = {**env, "PATH": str(python_factory.parent) + ":" + str(bin_dir)}
    assert shutil.which("factory", path=selected["PATH"]) == str(python_factory)
    assert shutil.which("factory", path=env["PATH"]) == str(previous)
    args = ["factory", "--help"]
    current = subprocess.run(
        args, env=selected, cwd=root, check=True, capture_output=True
    )
    prior = subprocess.run(args, env=env, cwd=root, check=True, capture_output=True)
    assert current.stdout and prior.stdout
    status_args = ["factory", "--json", "--workspace", "center", "status"]
    legacy_status = subprocess.run(
        status_args, env=env, cwd=root, capture_output=True, timeout=30
    )
    status = subprocess.run(
        status_args,
        env=selected,
        cwd=root,
        capture_output=True,
    )
    assert status.returncode == 5, status.stdout
    assert snapshot(root) == before
    return {
        "pythonHelpExit": current.returncode,
        "typescriptHelpExit": prior.returncode,
        "pythonSelected": str(python_factory),
        "typescriptSelected": str(previous),
        "typescriptTarget": str(previous.resolve()),
        "typescriptStatus": {
            "exit": legacy_status.returncode,
            "stdout": legacy_status.stdout.decode(),
            "stderr": legacy_status.stderr.decode(),
        },
        "pythonStatus": {
            "exit": status.returncode,
            "stdout": status.stdout.decode(),
            "stderr": status.stderr.decode(),
        },
        "workspaceImageSha256": hashlib.sha256(
            json.dumps(before, sort_keys=True).encode()
        ).hexdigest(),
        "workspaceUnchanged": True,
    }
