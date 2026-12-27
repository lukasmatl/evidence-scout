from ai_factory.equip.capabilities import CAPABILITY_IDS, TAXONOMY, coverage


def test_initial_taxonomy():
    assert len(TAXONOMY) == 12
    assert len(CAPABILITY_IDS) == 41
    assert {"verification.acceptance", "evidence.collection"} <= CAPABILITY_IDS


def test_coverage_uses_declarations_even_when_provider_named_after_missing_need():
    result = coverage(
        ["verification.acceptance", "evidence.collection", "verification.integration"],
        {
            "reports": ["evidence.collection"],
            "verification.integration": [
                "verification.evidence",
                "verification.acceptance",
            ],
        },
    )
    assert result.providers == {
        "evidence.collection": ("reports", "verification.integration"),
        "verification.acceptance": ("verification.integration",),
    }
    assert result.unmet == ("verification.integration",)


def test_no_providers_and_duplicate_needs():
    assert coverage(["delivery.tdd"] * 2, {}).unmet == ("delivery.tdd",)
