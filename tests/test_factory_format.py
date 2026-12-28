from ai_factory.commands.cli import main


def test_dependencies(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTORY_HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    tool = tmp_path / "depcruise"
    tool.write_text('#!/bin/sh\n'
                    'if [ "$1" = "--version" ]; then echo 18.9.1; else echo "$3"; fi\n')
    tool.chmod(0o755)
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        root.mkdir()

    def run(root, *args):
        return main(["architecture", "dependencies", "--workspace", str(root), *args])

    def check(root, fmt, *args):
        assert run(root, *args) == 0
        ext = "mmd" if fmt == "mermaid" else fmt
        path = root / ".evidence-scout/factory/architecture" / f"dependencies.{ext}"
        assert path.read_text().strip() == fmt

    check(a, "mermaid")
    (tmp_path / "config.toml").write_text('dependencies_format="dot"')
    local = a / ".evidence-scout/factory/config.toml"
    local.write_text('dependencies_format="d2"')
    check(a, "d2")
    check(b, "dot")
    check(a, "json", "--format", "json")
    for key in ("dependencies_format", "scope", "assets", "out"):
        local.write_text(f'{key}="unsafe"')
        assert run(a, "--out", "unexpected") == 2
        assert not (a / "unexpected").exists()
