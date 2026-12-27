import pytest
from jsonschema import Draft202012Validator, ValidationError

from review_scout.commands.contracts import SCHEMAS, validate
from review_scout.planning.identity import identity

SCOPE = identity("scope", {"members": {"β", "a"}, "tips": ["old", "new"]})


def test_identity():
    assert SCOPE == identity(
        "scope",
        {
            "tips": ["old", "new"],
            "members": {"a", "β"},
            "root": "/tmp/x",
            "timestamp": 1,
            "budget": 2,
        },
    )
    assert SCOPE != identity("scope", {"members": {"β", "a"}, "tips": ["new", "old"]})
    assert SCOPE != identity("scope", {"members": {"β", "b"}, "tips": ["old", "new"]})
    assert identity("bundle", {"changes": ["a"]}) != identity(
        "bundle", {"changes": ["b"]}
    )


@pytest.mark.parametrize(
    ("version", "extra"),
    [
        ("review-plan/1", dict(bundles=[], excluded_paths=[])),
        (
            "review-context/1",
            dict(
                bundle_id=identity("bundle", {"scope": SCOPE}),
                evidence=[],
                budget={"used": 0},
                omissions=[],
            ),
        ),
        (
            "review/1",
            dict(
                execution="none", evidence=[], observations=[], findings=[], rejected=[]
            ),
        ),
        (
            "review-claims/1",
            dict(
                scope=SCOPE,
                claims=[
                    dict(
                        id="lead",
                        behavior="missing",
                        trigger="empty",
                        consequence="failure",
                        next="compare",
                        refs=[{"id": "check"}],
                    )
                ],
            ),
        ),
    ],
)
def test_contract(version, extra):
    Draft202012Validator.check_schema(SCHEMAS[version])
    payload = {"schema": version, **extra}
    if version != "review-claims/1":
        payload.update(
            scope={"base": "main"},
            status="incomplete",
            coverage=dict(required="unknown", dependencies="unknown"),
            limitations=["Missing local main"],
        )
        validate(version, payload)
        payload.update(
            status="complete",
            coverage=dict(required="complete", dependencies="unknown"),
        )
        with pytest.raises(ValidationError):
            validate(version, payload)
        payload["scope"] = {"id": SCOPE}
    validate(version, payload)
    with pytest.raises(ValidationError):
        validate(version, {**payload, "schema": version + "0"})
    with pytest.raises(ValidationError):
        validate(version, {"schema": version})
