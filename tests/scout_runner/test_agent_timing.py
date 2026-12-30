from datetime import UTC, datetime, timedelta
from uuid import UUID

from scout_runner.storage.journal import Run, open_journal, query
from scout_runner.storage.report import summarize
from scout_runner.storage.timing import agent_seconds, pause_intervals
from scout_runner.tui.app import dashboard, summary


def test_runtime_freezes_across_reattach_and_multiple_pauses(tmp_path, monkeypatch):
    base = datetime(2026, 12, 31, tzinfo=UTC)

    def stamp(seconds):
        return (base + timedelta(seconds=seconds)).isoformat()

    run = Run("p", "c", stamp(0), stamp(1000), "active")
    with open_journal(tmp_path, run) as journal:
        identifier = UUID(journal.run_id)
        with journal.transition("inputs", "inputs", b'{"iterations":5}') as db:
            db.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes,spent)"
                " VALUES(?,'A',0,'active','{}',1)",
                (journal.run_id,),
            )
            db.execute(
                "INSERT INTO turns(launch_id,run_id,story_id,provider,version,"
                "request_digest,started,process_identity) "
                "VALUES('demo',?,'A','codex','1','x',?,'123')",
                (journal.run_id, stamp(5)),
            )

        def event(kind, seconds):
            status = "suspended" if kind == "suspended" else "active"
            with journal.transition(str(seconds), kind) as db:
                db.execute("UPDATE runs SET status=?", (status,))
                db.execute(
                    "UPDATE events SET timestamp=? WHERE operation_key=?",
                    (stamp(seconds), str(seconds)),
                )

        def read(seconds):
            with monkeypatch.context() as patch:
                patch.setattr("time.time", lambda: base.timestamp() + seconds)
                return query(tmp_path, identifier, None)

        assert read(10)["agent_seconds"] == 5
        event("suspended", 12.5)
        for seconds in (14, 68):
            snapshot = read(seconds)
            assert snapshot["agent_seconds"] == 7.5
            assert "Duration: 7s" in summary(snapshot["turns"][0]).plain
            assert "Elapsed agent time 7s" in dashboard(snapshot).plain
        event("continued", 70)
        assert read(73)["agent_seconds"] == 10.5
        event("suspended", 74)
        event("continued", 80)
        with journal.transition("end", "turn.result") as db:
            db.execute("UPDATE turns SET ended=?,outcome='completed'", (stamp(85),))
        assert read(500)["agent_seconds"] == 16.5
        assert summarize(read(500))["aggregate"]["duration_seconds"] == 16.5


def test_legacy_pause_outside_agent_turn():
    now = datetime(2026, 12, 31, 12, tzinfo=UTC)
    pauses = pause_intervals(
        [
            dict(type="paused", timestamp="2026-12-31 10:00:00"),
            dict(type="resumed", timestamp="2026-12-31 11:00:00"),
        ],
        now,
    )
    turn = dict(started="2026-12-31T11:59:55+00:00", ended=None)
    assert agent_seconds(turn, pauses, now) == 0
    assert agent_seconds(dict(turn, process_identity="123"), pauses, now) == 5


def test_stopped_controller_freezes_unfinished_turn(tmp_path):
    run = Run("p", "c", "2026-01-01T00:00:00+00:00", "end", "active")
    with open_journal(tmp_path, run) as journal:
        with journal.transition("test", "test") as db:
            db.execute("CREATE TABLE activity(generation INTEGER, data TEXT)")
            db.execute("""INSERT INTO activity VALUES(1,
                '{"phase":"stopped","heartbeat":1767225612}')""")
            db.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes)"
                " VALUES(?,'A',0,'active','{}')",
                (journal.run_id,),
            )
            db.execute(
                "INSERT INTO turns(launch_id,run_id,story_id,provider,version,"
                "request_digest,started,process_identity) "
                "VALUES('demo',?,'A','codex','1','x',?,'123')",
                (journal.run_id, run.started),
            )
        assert query(tmp_path, UUID(journal.run_id), None)["agent_seconds"] == 12
