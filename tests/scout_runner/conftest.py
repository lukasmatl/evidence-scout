import pytest
from pricing_config import SAMPLE


@pytest.fixture
def pricing(tmp_path):
    import json

    (tmp_path / "runner.toml").write_text(SAMPLE)
    (tmp_path / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
""")
    (tmp_path / "prd.json").write_text(
        json.dumps(
            dict(
                name="App",
                userStories=[
                    dict(
                        id="US-001",
                        title="Pricing",
                        description="Check prices",
                        priority=1,
                        passes=True,
                        acceptanceCriteria=["Prices", "Types"],
                    )
                ],
            )
        )
    )
