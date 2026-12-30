import json

from scout_runner.providers import codex, dsh
from scout_runner.tokens import by_story, counts


def test_usage():
    assert counts(
        {"input_tokens": 9, "cached_input_tokens": 5, "output_tokens": 1}
    ) == {"input": 9, "output": 1, "total": 10}
    assert (
        counts(
            dict(
                input_tokens=4,
                output_tokens=0,
                cache_read_input_tokens=7,
                cache_creation_input_tokens=1,
            )
        )["total"]
        == 12
    )
    assert counts(dict(inputTokens=3, outputTokens=4, totalTokens=12))["total"] == 12
    assert counts(dict(input_tokens=True, output_tokens=-1)) == dict.fromkeys(
        ("input", "output", "total"), "unknown"
    )


def test_story_retries():
    from scout_runner.tui.app import summary

    def turn(story, usage):
        return dict(story_id=story, started=None, ended=None, tokens=counts(usage))

    turns = [
        turn("A", dict(input_tokens=10, output_tokens=3)),
        turn("B", dict(total_tokens=60)),
        turn("A", dict(input_tokens=6, output_tokens=0)),
    ]
    totals = by_story(turns)
    assert totals["A"] == dict(input=16, output=3, total=19, attempts=2, partial=False)
    assert "Input: 16   Output: 3   Total: 19" in summary(turns[-1], totals["A"]).plain
    assert "Input: 6   Output: 0   Total: 6" in summary(turns[-1]).plain
    turns.append(turn("A", None))
    assert "Total: 19 (partial)" in summary(turns[-1], by_story(turns)["A"]).plain
    assert totals["B"]["input"] == "unknown"


def test_cumulative_updates_and_final_report():
    state = codex.Turn()
    for n in (10, 20):
        state, _ = codex.decode(
            state,
            json.dumps(
                dict(
                    type="token_count",
                    info=dict(total_token_usage=dict(input_tokens=n, output_tokens=2)),
                )
            ),
        )
    assert counts(state.usage)["total"] == 22
    state, _ = codex.decode(
        state, '{"type":"turn.completed","usage":{"input_tokens":22,"output_tokens":3}}'
    )
    assert counts(state.usage)["total"] == 25
    final, _ = dsh.decode(
        dsh.Turn(session="s"),
        json.dumps(
            dict(
                type="final",
                sessionId="s",
                reason={"kind": "completed"},
                usage=dict(prompt_tokens=5, completion_tokens=1),
            )
        ),
    )
    assert counts(final.usage)["total"] == 6


def test_ralph_story_layout():
    from scout_runner.tui.app import queue_rows, summary

    turn = dict(
        story_id="US-001",
        started="2026-12-27T22:20:41+00:00",
        ended="2026-12-27T22:22:27+00:00",
        tokens=counts(dict(input_tokens=422215, output_tokens=2317)),
    )
    header = summary(turn, width=154)
    assert header.cell_len == 154
    assert "Duration: 1m 46s" in header.plain
    assert header.plain.endswith("Input: 422,215   Output: 2,317   Total: 424,532")
    assert "\n" in summary(turn, width=74).plain
    run = dict(
        queue=[("US-001", "Package the independent runner")],
        stories=[dict(story_id="US-001", state="accepted")],
        turns=[turn],
    )
    label = next(queue_rows(run, 32)).prompt.plain
    assert label.startswith("✓ US-001 ")
    assert label.endswith("c── t424.5k")
