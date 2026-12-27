import json

import pytest

from code_scout.invariant.schema import Call, load_rules, parse_rules


@pytest.fixture
def document():
    return {
        "version": 1,
        "rules": [
            {
                "id": "publish",
                "scope": ["src"],
                "sink": {"symbol": "store.publish", "argument": 0},
                "requires": [
                    {"symbol": "checks.valid", "argument": 0},
                    {"symbol": "checks.allowed", "argument": 1},
                ],
            }
        ],
    }


def test_conjunction(tmp_path, document):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(document))
    (rule,) = load_rules(path)
    assert rule.requires == (Call("checks.valid", 0), Call("checks.allowed", 1))
    assert rule.sink == Call("store.publish", 0)
    assert rule.scope == ("src",)


@pytest.mark.parametrize("version", [True, 1.0, 2, "1"])
def test_version(document, version):
    document["version"] = version
    with pytest.raises(ValueError, match="Unsupported invariant version"):
        parse_rules(document)


def test_duplicate(document):
    document["rules"] *= 2
    with pytest.raises(ValueError, match=r"rules\[1\].id: duplicate ID 'publish'"):
        parse_rules(document)


@pytest.mark.parametrize(
    "scope", [[], "src", [""], [None], ["../src"], ["/src"], ["C:/src"], ["a//b"]]
)
def test_scope(document, scope):
    document["rules"][0]["scope"] = scope
    with pytest.raises(ValueError, match="scope"):
        parse_rules(document)


@pytest.mark.parametrize("position", [-1, False, 1.5, "0", None])
def test_position(document, position):
    rule = document["rules"][0]
    for call in [rule["sink"], *rule["requires"]]:
        call["argument"] = position
        with pytest.raises(ValueError, match="argument: expected non-negative integer"):
            parse_rules(document)
        call["argument"] = 0


def test_empty(document):
    document["rules"][0]["requires"] = []
    with pytest.raises(ValueError, match="requires: expected non-empty array"):
        parse_rules(document)


def test_malformed(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text("{")
    with pytest.raises(ValueError, match="Invalid rules JSON at line 1, column 2"):
        load_rules(path)
