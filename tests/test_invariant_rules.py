import ast

from code_scout.invariant.operations import operation_sites
from code_scout.invariant.schema import parse_rules
from code_scout.invariant.snapshot import Inventory
from code_scout.storage.source_revisions import SourceRevision


def index(files):
    (rule,) = parse_rules(
        dict(
            version=1,
            rules=[
                dict(
                    id="r",
                    scope=["."],
                    sink=dict(symbol="store.publish", argument=1),
                    requires=[dict(symbol="checks.valid", argument=0)],
                )
            ],
        )
    )
    return operation_sites(
        Inventory(
            "s",
            {
                p: (SourceRevision(p + "-rev", "repo", p, "digest"), ast.parse(source))
                for p, source in files.items()
            },
            (),
            (),
            True,
        ),
        rule,
    )


def test_sites():
    sites = index(
        {
            "store.py": "def publish(a,b): pass\npublish(x,y)",
            "other.py": "def publish(a,b): pass\npublish(x,y)",
            "a.py": "import store as s\nfrom store import publish as send"
            + "\ndef run(x,y):\n s.publish(x,y); send(y,x)",
        }
    )
    assert [(s.caller, s.argument.id, s.revision_id) for s in sites] == [
        ("a.run", "y", "a.py-rev"),
        ("a.run", "x", "a.py-rev"),
        ("store", "y", "store.py-rev"),
    ]
    assert sites[0].span == (4, 1, 4, 15)


def test_unknown():
    sites = index(
        {
            "a.py": """from store import publish
def run(publish):
 publish(x,y)
getattr(store,"publish")(x,y)
publish(*args)
publish(x,b=y)
publish(x)
""",
            "b.py": "from store import publish\nfrom other"
            + " import publish\npublish(x,y)",
        }
    )
    assert [s.uncertainty for s in sites] == [
        "shadowed or dynamic binding",
        "dynamic call",
        "unsupported arguments",
        "unsupported arguments",
        "missing positional argument",
        "ambiguous import",
    ]
    assert all(s.argument is None for s in sites)
