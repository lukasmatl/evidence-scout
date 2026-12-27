import re
from pathlib import Path


def test_release_references():
    directory = Path(__file__).resolve().parents[1]
    guide = (directory.parents[1] / "docs/review-scout.md").read_text()
    references = re.findall(
        r"^- T(\d+) `(\w+/test_\w+\.py)::(test_\w+)(.*?)`$", guide, re.M
    )
    assert [int(row[0]) for row in references] == list(range(1, 11))
    for case, filename, function, parameter in references:
        source = (directory / filename).read_text()
        assert re.search(rf"^def {function}\(", source, re.M)
        if parameter:
            assert parameter == f"[T{case}]"
            assert f'"T{case}"' in source
