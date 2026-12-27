import pytest

from tests.ai_factory.packaging.test_coexistence import combined_wheel


@pytest.fixture(scope="session")
def installed_python(tmp_path_factory):
    return combined_wheel(tmp_path_factory.mktemp("wheel"))
