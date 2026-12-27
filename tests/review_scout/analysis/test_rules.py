import json
from types import SimpleNamespace

import pytest

from review_scout.planning.identity import identity
from review_scout.planning.rules import load_rules, match_rules


def manifest(*rules):
    return json.dumps(dict(schema="review-rules/1", rules=rules))


RULE = dict(
    id="a",
    revision="1",
    axis="spec",
    criteria=["C"],
    skills=["touch marker"],
    globs=["src/**/*.ts"],
    language="typescript",
)


def test_rules(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert load_rules(tmp_path, None) == (None, [])
    path = tmp_path / "rules.json"
    path.write_text(
        manifest(RULE, dict(RULE, id="b", axis="standards", globs=["lib/*"]))
    )
    digest, rules = load_rules(tmp_path, path)
    matches = match_rules(
        SimpleNamespace(old_path="src/a.ts", new_path="lib/b.ts"), rules
    )
    assert [(m["id"], m["axis"], m["side"], m["glob"]) for m in matches] == [
        ("a", "spec", "old", "src/**/*.ts"),
        ("b", "standards", "new", "lib/*"),
    ]
    assert all(m["authority"] == "guidance" for m in matches)
    assert not match_rules(
        SimpleNamespace(old_path=None, new_path="lib/sub/b.ts"), rules
    )
    assert not (tmp_path / "marker").exists()
    path.write_text(manifest(dict(RULE, revision="2"), rules[1]))
    assert identity("scope", dict(rules=digest)) != identity(
        "scope", dict(rules=load_rules(tmp_path, path)[0])
    )
    link = tmp_path / "link.json"
    link.symlink_to(path)
    for invalid in [link, tmp_path / ".." / "rules.json"]:
        with pytest.raises(ValueError):
            load_rules(tmp_path, invalid)


@pytest.mark.parametrize(
    "data",
    [
        "{",
        " " * 65537,
        manifest(RULE, RULE),
        manifest().replace("/1", "/2"),
        manifest(dict(RULE, criteria="C")),
        *(
            manifest(dict(RULE, globs=[g]))
            for g in ["../x", "/x", "a//b", "a\\b", "a/**x"]
        ),
    ],
)
def test_invalid(tmp_path, data):
    path = tmp_path / "rules.json"
    path.write_text(data)
    with pytest.raises(ValueError):
        load_rules(tmp_path, path)
