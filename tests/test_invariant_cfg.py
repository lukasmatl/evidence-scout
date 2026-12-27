import ast

from code_scout.invariant.cfg import Edge, build_cfg


def test_join_and_negated_terminal():
    source = """def f(x):
    prepare(x)
    if not valid(x):
        reject(x)
    else:
        accept(x)
    if bad(x):
        raise Error()
    publish(x)
    return
    dead()
"""
    function = ast.parse(source).body[0]
    graph = build_cfg(function)
    start, branch, left, right, check, error, sink, end, dead = graph.nodes
    assert graph.entry == start
    assert graph.nodes[start].edges == (Edge(branch),)
    assert graph.nodes[branch].predicate is function.body[1].test.operand
    assert graph.nodes[branch].edges == (Edge(left, False), Edge(right, True))
    assert graph.nodes[left].edges == graph.nodes[right].edges == (Edge(check),)
    assert graph.nodes[check].edges == (Edge(error, True), Edge(sink, False))
    assert graph.nodes[error].edges == graph.nodes[end].edges == ()
    assert graph.nodes[sink].edges == (Edge(end),)
    assert sink == (9, 4, 9, 14)
    assert graph.unreachable == {dead}
    assert list(build_cfg(ast.parse(source).body[0]).nodes) == list(graph.nodes)


def test_opaque_regions_and_early_exit():
    graph = build_cfg(
        ast.parse("""def f(x):
    if x:
        return
    for item in x:
        check(item)
    while x:
        break
    try:
        verify(x)
    finally:
        cleanup()
    save(x)
""").body[0]
    )
    branch, terminal, loop, repeat, handler, sink = graph.nodes
    assert graph.nodes[branch].edges == (Edge(terminal, True), Edge(loop, False))
    assert not graph.nodes[terminal].edges
    assert [node.unsupported for node in graph.nodes.values()] == [
        None,
        None,
        "For",
        "While",
        "Try",
        None,
    ]
    assert graph.nodes[loop].edges == (Edge(repeat),)
    assert graph.nodes[repeat].edges == (Edge(handler),)
    assert graph.nodes[handler].edges == (Edge(sink),)
    assert graph.nodes[sink].edges == (Edge(None),)
