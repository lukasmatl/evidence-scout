"""Terminal queue and controller commands."""

import asyncio
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from scout_runner.storage.journal import adjust, query, request_cancel, request_pause


def queue_rows(run, width=None):
    stories = {row["story_id"]: row for row in run["stories"]}
    accepted = {key for key, row in stories.items() if row["state"] == "accepted"}
    tokens = {}
    for turn in run["turns"]:
        amount = turn["tokens"]["total"]
        if isinstance(amount, int):
            tokens[turn["story_id"]] = tokens.get(turn["story_id"], 0) + amount
    for key, title in run.get("queue", [(key, "") for key in stories]):
        row = stories.get(key, {})
        waiting = [
            parent
            for parent in run.get("blockers", {}).get(key, [])
            if parent not in accepted
        ]
        state = row.get("state", "blocked" if waiting else "ready")
        reason = row.get("reason") or (
            f"waiting for {', '.join(waiting)}" if waiting else ""
        )
        if width:
            usage = f" ×{row['spent']}" if row.get("spent") else ""
            if key in tokens:
                usage = f" {tokens[key]}t"
            label = Text(
                "✓ done" if state == "accepted" else state,
                style="#57df99" if state == "accepted" else "",
            )
            label.append(f" {key} ")
            title_text = Text(title.replace("\n", " "))
            title_text.truncate(
                max(0, width - label.cell_len - len(usage)), overflow="ellipsis"
            )
            label.append(title_text)
            label.append(usage)
            yield Option(label, id=key)
            continue
        yield Option(
            Text(
                f"{key}  {state}  attempts {row.get('spent', 0)}  "
                f"{title} {reason}".strip()
            ),
            id=key,
        )


def story_detail(run, key):
    evidence = next(
        (row for row in reversed(run["evidence"]) if row["story_id"] == key), None
    )
    if evidence is None:
        return f"{key}  Gates: pending"
    failures = ", ".join(json.loads(evidence["gate_ids"]))
    return (
        f"{key}  Last verified candidate: {evidence['candidate_digest']}\n"
        f"Failed gates: {failures or 'none recorded'}\n"
        f"Evidence: {evidence['scout_run_id']}"
    )


class Output(VerticalScroll):
    story = None
    content = None
    unread = False

    def action_scroll_end(self):
        self.unread = False
        self.border_subtitle = ""
        self.scroll_end(animate=False)

    def watch_scroll_y(self, old, new):
        super().watch_scroll_y(old, new)
        if new >= self.max_scroll_y:
            self.unread = False
            self.border_subtitle = ""

    def show_story(self, key, body):
        if self.story == key and self.content == body:
            return
        follow = self.story != key or self.scroll_y >= self.max_scroll_y
        if (
            not follow
            and self.content
            and body.plain.count("\n") > self.content.plain.count("\n")
        ):
            self.unread = True
            self.border_subtitle = "New lines · End to follow"
        self.story = key
        self.content = body
        self.query_one(Static).update(body)
        if follow and key != "dashboard":
            self.call_after_refresh(self.action_scroll_end)


def summary(turn):
    start, end = turn["started"], turn["ended"]
    duration = "—"
    if start:
        finish = datetime.fromisoformat(end) if end else datetime.now(UTC)
        duration = f"{int((finish - datetime.fromisoformat(start)).total_seconds())}s"
    tokens = turn["tokens"]
    return (
        f"Start {start or '—'}  End {end or '—'}  Duration {duration}\n"
        f"Tokens  Input {tokens['input']}  Output {tokens['output']}  "
        f"Total {tokens['total']}"
    )


def dashboard(run):
    from scout_runner.storage.report import summarize

    progress = run.get("progress", {})
    states = {s["story_id"]: s["state"] for s in run["stories"]}
    done = set(run.get("inherited", []))
    done.update(k for k, state in states.items() if state in ("accepted", "inherited"))
    tasks = set(dict(run.get("queue", []))) | set(states) | done
    used = run["iterations"]
    limit = run.get("iteration_limit")
    remaining = max(0, limit - used) if limit else "unlimited"
    elapsed = datetime.now(UTC) - datetime.fromisoformat(run["started"])
    metrics = summarize(run)["aggregate"]
    coverage = run["spend_coverage"]
    cost = run["cost_usd"]
    price = f"${cost:.4f}" if cost is not None else "incomplete"
    lines = [
        f"Delivery status {run['status']}",
        f"Stories  {len(done)}/{len(tasks)} complete "
        f"  inherited {len(run.get('inherited', []))}",
        "   ".join(
            f"{key} {progress.get(key, 0)}"
            for key in ("remaining", "active", "blocked", "failed")
        ),
        f"Iterations  {used} used   {remaining} remaining "
        f"  Elapsed {int(elapsed.total_seconds())}s",
        f"Repairs {metrics['repaired']}   Gate failures: "
        + (", ".join(metrics["gate_failure_ids"]) or "none"),
        f"Cost {price}   coverage {coverage['reported']}/{coverage['total']}",
    ]
    for kind in ("input", "output", "total"):
        values = [
            t["tokens"][kind]
            for t in run["turns"]
            if isinstance(t["tokens"][kind], int)
        ]
        if values:
            lines.append(
                f"{kind.title()} tokens {sum(values)} ({len(values)} turns reporting)"
            )
    lines.append("\nRepositories")
    for repo, keys in run.get("repositories", {}).items():
        selected = tasks.intersection(keys)
        lines.append(f"{repo}  {len(selected & done)}/{len(selected)} complete")
    if not run.get("repositories"):
        lines.append("Repository breakdown unavailable")
    for key, parents in progress.get("unmet_dependencies", {}).items():
        if parents:
            lines.append(f"{key} waits for {', '.join(parents)}")
    return Text("\n".join(lines))


class Navigator(OptionList):
    BINDINGS = [
        ("up,k", "cursor_up", "Up"),
        ("down,j", "cursor_down", "Down"),
        ("enter", "select", "Details"),
    ]


class Help(ModalScreen):
    BINDINGS = [("escape", "dismiss", "Back"), ("question_mark", "dismiss", "Close")]

    def compose(self):
        yield Input(placeholder="Filter shortcuts")
        yield Static(id="shortcuts", markup=False)

    def on_mount(self):
        self.show_keys("")
        self.query_one(Input).focus()

    def on_input_changed(self, event):
        self.show_keys(event.value)

    def show_keys(self, search):
        lines = self.app.shortcuts()
        self.query_one(Static).update(
            "\n".join(line for line in lines if search.lower() in line.lower())
            + "\nEsc close"
        )


class QueueApp(App):
    mode = 0
    trace = 0
    tree = False

    def action_inspect_panel(self, key):
        if key == "o":
            self.mode = (self.mode + 1) % 3
        elif key == "O":
            self.mode = 2
        elif key == "t":
            self.trace = (self.trace + 1) % 3
        else:
            self.tree = not self.tree
        self.render_panel()

    BINDINGS = [
        ("f", "failure", "Failed checks"),
        ("comma", "settings", "Settings"),
        ("a", "agent", "Agent/Model"),
        ("q", "quit", "Detach"),
        ("escape", "back", "Back"),
        ("c", "cancel", "Cancel"),
        ("y", "confirm", "Confirm"),
        ("n", "decline", "Decline"),
        ("v", "switch", "View"),
        ("h", "hide", "Closed"),
        ("r", "refresh_run", "Refresh"),
        ("question_mark", "help", "Help"),
        ("s", "recover", "Recover"),
        ("p", "pause", "Pause/resume"),
        ("plus", "increase", "+10"),
        ("minus", "decrease", "-10"),
        ("o", "inspect_panel('o')", "Cycle"),
        ("O", "inspect_panel('O')", "Prompt"),
        ("t", "inspect_panel('t')", "Trace"),
        ("T", "inspect_panel('T')", "Tree"),
        ("d", "dashboard", "Dashboard"),
        ("ctrl+c", "cancel", "Interrupt"),
    ]
    CSS = """
    Help { padding: 2 4; background: #152945; }
    Screen { background: #081426; color: #e1ebff; }
    #status, #keys { height: 1; background: #152945; text-wrap: nowrap; }
    #keys { color: #a4caff; }
    Horizontal { height: 1fr; }
    OptionList, Output { height: 1fr; background: #081426; border: solid #384e69;
        padding: 0; }
    OptionList { width: 20%; }
    #panel { width: 1fr; }
    #summary { background: #254569; height: auto; }
    Output { width: 1fr; overflow-y: auto; }
    OptionList:focus, Output:focus { border: solid #409aff; }
    OptionList > .option-list--option { padding: 0; }
    OptionList > .option-list--option-highlighted { background: #214782; }
    OptionList:focus > .option-list--option-highlighted { background: #2056ab; }
    """

    def __init__(self, workspace: Path, run_id: UUID | None):
        super().__init__()
        self.workspace = workspace
        self.run_id = run_id
        self.iterations_view = False
        self.hide_closed = False
        self.selections = {}
        self.sequence = -1
        self.detail = None
        self.confirming = False

    def compose(self) -> ComposeResult:
        yield Static(id="status", markup=False)
        from textual.containers import Horizontal, Vertical

        with Horizontal():
            yield Navigator()
            with Vertical(id="panel"):
                yield Static(id="title", markup=False)
                yield Static(id="summary", markup=False)
                yield Output(Static(id="details", markup=False))
        yield Static(id="keys", markup=False)

    def on_option_list_option_selected(self, event):
        if not self.confirming:
            self.detail = event.option.id
            if self.size.width < 120:
                self.query_one(Output).story = None
            self.query_one(Output).focus()
            self.render_panel()

    def render_panel(self):
        queue = self.query_one(OptionList)
        details = self.query_one(Output)
        compact = self.size.width < 120
        queue.display = not compact or self.detail is None
        self.query_one("#panel").display = not compact or self.detail is not None
        queue.styles.width = "100%" if compact else "20%"
        queue.border_title = "Iterations" if self.iterations_view else "Tasks"
        details.border_title = r"Details \[Output]"
        run = self.snapshot_data
        if self.dashboard_open:
            details.border_title = "Progress dashboard"
            self.query_one("#title", Static).update("Run overview")
            self.query_one("#summary", Static).update("d or Esc to return")
            details.show_story("dashboard", dashboard(run))
            self.query_one("#keys", Static).update("d dashboard · Esc back · r refresh")
            return
        activity = run["activity"]
        selected = queue.highlighted_option
        if selected:
            launch = selected.id if self.iterations_view else None
            key = self.turns_by_id[launch]["story_id"] if launch else selected.id
            turns = [
                t
                for t in run["turns"]
                if t["story_id"] == key and (not launch or t["launch_id"] == launch)
            ]
            latest = turns[-1] if turns else None
            title = dict(run.get("queue", [])).get(key, "")
            provider = latest["provider"] if latest else run["active_provider"] or "—"
            self.query_one("#title", Static).update(f"{key} · {provider} · {title}")
            self.query_one("#summary", Static).update(
                summary(latest) if latest else "Pending"
            )
            body = Text(
                f"Repo {self.workspace.name}   Phase {activity.get('phase')}   "
                f"Heartbeat {activity['health']}\n{story_detail(run, key)}"
            )
            details.border_title = (r"Details \[Output]", "Output", "Prompt")[self.mode]
            row = next((r for r in run["stories"] if r["story_id"] == key), {})
            failed = next(
                (
                    json.loads(e["gate_ids"])
                    for e in reversed(run["evidence"])
                    if e["story_id"] == key
                ),
                None,
            )
            for criterion in json.loads(row.get("input_hashes", "{}")).get(
                "criteria", []
            ):
                body.append(f"\nCriterion {criterion['ordinal']} ")
                for gate in criterion["gates"]:
                    state = (
                        "pending"
                        if failed is None
                        else "failed"
                        if gate in failed
                        else "passed"
                    )
                    body.append(f"{gate} {state} ")
            if self.mode:
                body = Text("Prompt · partial preview" if self.mode == 2 else "Output")
            groups = {}
            for item in run["output"]:
                if item["story_id"] == key:
                    groups.setdefault(item["launch"], []).append(item)
            for turn in turns:
                number = turn["iteration"] or turn["attempt"]
                body.append(
                    f"\n\nIteration {number} · {turn['provider']}\n", "bold #57df99"
                )
                body.append(summary(turn), "#a4caff")
                items = groups.get(turn["launch_id"], [])
                if self.mode == 2:
                    preview = "".join(
                        i["fragment"] for i in items if i["stream"] == "prompt"
                    )
                    body.append("\n" + (preview[:4096] or "Prompt unavailable"))
                    continue
                for item in items:
                    if item["stream"] in ("prompt", "trace"):
                        continue
                    line = str(item["fragment"])
                    command = item["stream"] in ("command", "stdin") or line.startswith(
                        "$ "
                    )
                    body.append("\n" + line, "bold cyan" if command else "#e1ebff")
                    if item["truncated"]:
                        body.append(" [truncated]", "yellow")
            if not turns and self.mode:
                body.append(" unavailable")
            if self.trace or self.tree:
                body.append("\nTrace · partial" if self.trace else "\nSubagent tree")
                nodes = []
                for item in groups.get(latest["launch_id"], []) if latest else []:
                    if item["stream"] == "trace":
                        try:
                            node, parent, label = json.loads(item["fragment"])
                        except ValueError:
                            continue
                        nodes.append((node, parent, label))
                if not nodes or self.tree and not any(p for _, p, _ in nodes):
                    body.append(" unavailable")
                else:
                    parents = {n: p for n, p, _ in nodes}
                    for node, parent, label in nodes:
                        seen = set()
                        while self.tree and parent and parent not in seen:
                            seen.add(parent)
                            parent = parents.get(parent)
                        body.append("\n" + "  " * len(seen) + label)
                        if self.trace == 2 or self.tree:
                            body.append(f" [{node}]")
            details.show_story((self.iterations_view, selected.id, self.mode), body)
        else:
            self.query_one("#title", Static).update("No selection")
            self.query_one("#summary", Static).update("")
            details.show_story(None, Text(""))
        queue.border_subtitle = (
            "" if selected else "No iterations" if self.iterations_view else "No tasks"
        )
        self.query_one("#keys", Static).update(
            " · ".join(
                sorted(
                    self.shortcuts(),
                    key=lambda label: label.split()[0] not in ("q", "v", "?"),
                )
            )
        )

    def shortcuts(self):
        if self.confirming:
            yield "Resume?" if self.recovering else "Cancel run?"
        elif self.detail:
            yield "Esc back"
        elif self.query_one(OptionList).option_count:
            for keys, _, description in Navigator.BINDINGS:
                key = keys.replace("up", "↑").replace("down", "↓").replace(",", "/")
                yield key.capitalize() + (
                    " details" if description == "Details" else ""
                )
        else:
            yield "Enter disabled (empty)"
        for key, action, label in self.BINDINGS:
            if action == "back":
                if self.confirming:
                    yield "Esc back"
                continue
            if (action in ("confirm", "decline")) != self.confirming:
                continue
            if action == "hide":
                if self.iterations_view:
                    continue
                label = "show" if self.hide_closed else "hide"
            if action == "switch":
                label = "tasks" if self.iterations_view else "iterations"
            if action == "cancel" and self.snapshot_data["cancel_requested"]:
                label = "disabled (already requested)"
            yield f"{'?' if key == 'question_mark' else key} {label.lower()}"

    def check_action(self, action, parameters):
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return False
        if self.confirming:
            return action in ("back", "confirm", "decline")
        if self.dashboard_open:
            return action in ("dashboard", "back", "refresh_run", "quit", "detach")
        return action not in ("confirm", "decline")

    dashboard_open = False

    def action_agent(self):
        choice = self.snapshot_data.get("choice") or {}
        settings = " ".join(filter(None, choice.values()))
        self.notice = (settings or "Pinned") + " · Start a new run to change"

    def action_settings(self):
        run = self.snapshot_data
        choice = run.get("choice") or {}
        provider = choice.get("agent") or run.get("default_provider", "default")
        self.notice = "+/-10 iterations"
        self.query_one("#status", Static).update(self.notice)
        self.query_one("#keys", Static).update(
            f"Pinned {provider} {choice.get('model') or 'default'} "
            f"{choice.get('variant') or 'default'} · {run.get('caps', '')}"
        )

    def action_dashboard(self):
        self.dashboard_open = not self.dashboard_open
        if self.dashboard_open:
            self.previous_detail = self.detail
            self.detail = "dashboard"
            self.render_panel()
            self.query_one(Output).focus()
        else:
            self.detail = self.previous_detail
            self.render_panel()
            self.query_one(Output if self.detail else OptionList).focus()

    def action_help(self):
        self.push_screen(Help())

    def action_decline(self):
        self.action_back()

    def action_switch(self):
        self.selections[self.iterations_view] = getattr(
            self.query_one(OptionList).highlighted_option, "id", None
        )
        self.iterations_view = not self.iterations_view
        self.detail = None
        self.populate()
        self.query_one(OptionList).focus()

    def action_hide(self):
        if not self.iterations_view:
            self.hide_closed = not self.hide_closed
            self.populate()

    async def action_refresh_run(self):
        await self.poll_queue()

    def action_back(self):
        if self.dashboard_open:
            return self.action_dashboard()
        if self.recovering:
            self.recovering = False
            self.notice = ""
            self.call_later(self.poll_queue)
        if self.confirming:
            self.confirming = False
            self.query_one(Output if self.detail else OptionList).focus()
        else:
            self.detail = None
            self.query_one(OptionList).focus()
        self.render_panel()

    async def action_failure(self):
        from scout_runner.evidence.completion import failed_checks

        if self.iterations_view or not self.run_id:
            return
        key = getattr(self.query_one(OptionList).highlighted_option, "id", None)
        try:
            run = await asyncio.to_thread(
                query, self.workspace, self.run_id, None, limit=-1
            )
            prior = next(e for e in reversed(run["evidence"]) if e["story_id"] == key)
            report, gates = await asyncio.to_thread(
                failed_checks, self.workspace, prior
            )
        except Exception:
            self.notify("No inspectable failed check")
            return
        lines = [
            "Failed checks · Y confirm full profile retry · Esc back",
            f"Candidate {report['candidate_digest']}",
            prior["scout_run_id"],
        ]
        for gate in gates:
            lines.extend(
                [
                    f"Repo {', '.join(gate['repository_ids'])} · {gate['id']}",
                    "Command " + json.dumps(gate["argv"]),
                    f"Exit {gate['exit_code']} · FAIL · diagnostics redacted",
                    "stderr bytes "
                    + str(
                        (gate.get("stderr") or {}).get("original_size_bytes", "unknown")
                    ),
                    "stdout bytes "
                    + str(
                        (gate.get("stdout") or {}).get("original_size_bytes", "unknown")
                    ),
                ]
            )
        self.push_screen(FailureScreen(key, prior["scout_run_id"], "\n".join(lines)))

    notice = ""
    recovering = False

    def resume_command(self):
        return ["scout-runner", "resume", str(self.run_id)]

    async def preview_resume(self):
        process = await asyncio.create_subprocess_exec(
            *self.resume_command(),
            "--preview",
            cwd=self.workspace,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        output, error = await process.communicate()
        if not output:
            self.notice = error.decode()[:60] or "Preview failed"
            return
        result = json.loads(output)
        self.notice = result["blocker"] or (
            f"Recover {result['pending_action']}"
            f" · {len(result['changed_files'])} files · y/n"
        )
        self.recovering = not result["blocker"] and result["pending_action"] != "none"
        self.confirming = self.recovering

    async def control(self, delta):
        run = self.snapshot_data
        self.notice = ""
        try:
            if run["cancel_requested"]:
                self.notice = "Cancellation pending"
            elif delta:
                ack = await asyncio.to_thread(
                    adjust, self.workspace, self.run_id, delta, uuid4()
                )
                self.notice = (
                    ack.get("reason") or f"Limit {ack['old']} → {ack['iterations']}"
                )
                if ack.get("continue"):
                    await self.preview_resume()
                    self.notice = f"Limit {ack['iterations']} " + self.notice
            elif run["status"] == "active":
                await asyncio.to_thread(request_pause, self.workspace, self.run_id)
            elif run["status"] != "pause.requested":
                await self.preview_resume()
        except (ValueError, OSError) as exc:
            self.notice = str(exc)
        await self.poll_queue()

    async def action_recover(self):
        try:
            await self.preview_resume()
        except (ValueError, OSError) as exc:
            self.notice = str(exc)
        await self.poll_queue()

    async def action_pause(self):
        await self.control(0)

    async def action_increase(self):
        await self.control(10)

    async def action_decrease(self):
        await self.control(-10)

    def action_cancel(self):
        if not self.snapshot_data["cancel_requested"]:
            self.confirming = True
            self.set_focus(None)
            self.render_panel()

    async def action_confirm(self):
        if self.confirming:
            self.confirming = False
            self.query_one(Output if self.detail else OptionList).focus()
            self.render_panel()
            try:
                if self.recovering:
                    self.recovering = False
                    subprocess.Popen(
                        self.resume_command(),
                        cwd=self.workspace,
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    self.notice = "Resume requested"
                else:
                    await asyncio.to_thread(request_cancel, self.workspace, self.run_id)
            except (ValueError, OSError) as exc:
                self.notice = str(exc)
            await self.poll_queue()

    async def on_mount(self):
        await self.poll_queue()
        self.set_interval(0.5, self.poll_queue)

    async def poll_queue(self):
        run = await asyncio.to_thread(
            query, self.workspace, self.run_id, None, limit=-1
        )
        if isinstance(self.screen, ModalScreen):
            return
        cost = run["cost_usd"]
        price = "unknown" if cost is None else f"${cost:.2f}"
        elapsed = datetime.now(UTC) - datetime.fromisoformat(run["started"])
        count = sum(row["state"] == "accepted" for row in run["stories"])
        total = len(run.get("queue", run["stories"]))
        if "progress" in run:
            count = int(run["progress"]["display"].split("/")[0])
        filled = 10 * count // max(total, 1)
        bar = "█" * filled + "░" * (10 - filled)
        limit = run.get("iteration_limit") or "∞"
        used = run["iterations"]
        left = run["status"] + (" cancel requested" if run["cancel_requested"] else "")
        if run.get("choice"):
            left += " " + " ".join(filter(None, run["choice"].values()))
        left += " " + self.notice if self.notice else ""
        right = f"{count}/{total} [{used}/{limit}] {int(elapsed.total_seconds())}s"
        if self.size.width >= 120:
            prefix = f"{run['active_provider'] or 'idle'}  journal  "
            right = f"{prefix}cost {price}  {bar}  {right}"
        self.query_one("#status", Static).update(
            left + right.rjust(self.size.width - len(left))
        )
        self.snapshot_data = run
        self.populate()

    def populate(self):
        run = self.snapshot_data
        self.turns_by_id = {t["launch_id"]: t for t in run["turns"]}
        version = (
            self.iterations_view,
            self.hide_closed,
            list(self.turns_by_id),
            self.size.width,
            run.get("queue"),
            run["stories"],
            run.get("blockers"),
            [(t["story_id"], t["tokens"]) for t in run["turns"]],
        )
        if self.sequence == version:
            self.render_panel()
            return
        self.sequence = version
        queue = self.query_one(OptionList)
        selected = queue.highlighted_option
        if self.iterations_view:
            options = [
                Option(
                    Text(
                        f"#{turn['iteration'] or turn['attempt']} "
                        f"{turn['story_id']} {turn['provider']}"
                    ),
                    id=launch,
                )
                for launch, turn in self.turns_by_id.items()
            ]
        else:
            closed = {
                row["story_id"] for row in run["stories"] if row["state"] == "accepted"
            }
            width = self.size.width
            columns = width // 5 if width >= 120 else width
            options = [
                option
                for option in queue_rows(run, columns - 4 if width >= 80 else None)
                if not self.hide_closed or option.id not in closed
            ]
        index = queue.highlighted or 0
        target = self.selections.pop(self.iterations_view, None)
        if target is None and selected:
            target = selected.id
        queue.clear_options().add_options(options)
        queue.highlighted = next(
            (i for i, option in enumerate(options) if option.id == target),
            min(index, len(options) - 1) if options else None,
        )
        if (
            self.detail
            and not self.dashboard_open
            and not any(o.id == self.detail for o in options)
        ):
            self.detail = None
            queue.display = True
            queue.focus()

        self.render_panel()

    def on_option_list_option_highlighted(self):
        self.render_panel()

    def on_resize(self):
        if hasattr(self, "snapshot_data"):
            self.call_after_refresh(self.poll_queue)


class Preview(App):
    BINDINGS = [
        ("s", "start", "Start"),
        ("q", "quit", "Quit"),
        ("comma", "settings", "Settings"),
        ("a", "agent", "Agent/Model"),
        ("l", "load", "Load Epic"),
        ("g", "scope", "Scope"),
        ("G", "reset", "Reset"),
        ("r", "refresh", "Refresh"),
        ("escape", "cancel", "Cancel"),
    ]
    CSS = QueueApp.CSS + "OptionList { width: 100%; }"

    def __init__(self, plan, policy):
        super().__init__()
        self.plan = plan
        self.full = plan
        self.base_policy = policy
        self.policy = policy
        self.started = False
        self.path = None
        self.span = getattr(plan, "task_range", None)
        self.scope = "Selected"

    def compose(self):
        yield Static(id="status", markup=False)
        yield Static(id="details", markup=False)
        yield OptionList()
        yield Static(
            "s start · , Settings · a Agent/Model · q quit · l load · g scope "
            "· G reset · r refresh",
            id="keys",
        )

    def on_mount(self):
        self.show_plan()

    def show_plan(self):
        queue = self.query_one(OptionList)
        queue.clear_options()
        choice = getattr(self.policy, "choice", None) or {}
        settings = " ".join(filter(None, choice.values())) or self.policy.provider
        self.query_one("#status", Static).update(
            f"Ready · {self.plan.name} · {settings} · {self.scope}"
        )
        selected = [s.id for s in self.plan.stories if not s.inherited]
        excluded = [s.id for s in self.full.stories if s.id not in selected]
        turns = getattr(self.policy, "iterations", 0) or "unlimited"
        self.query_one("#details", Static).update(
            f"Selected: {', '.join(selected) or 'none'} · Budget: {turns} iterations\n"
            f"Excluded: {', '.join(excluded) or 'none'}"
        )
        for story in self.full.stories:
            included = story.id in selected
            if self.scope != "All" and included != (self.scope == "Selected"):
                continue
            deps = ", ".join(getattr(story, "depends_on", ())) or "none"
            label = "" if included else "Excluded · "
            queue.add_option(
                Option(
                    Text(f"{label}{story.id}  {story.title} · depends on {deps}"),
                    id=story.id,
                )
            )
        queue.highlighted = 0 if queue.option_count else None
        queue.focus()

    def action_scope(self):
        scopes = ["Selected", "All", "Excluded"]
        if not self.started and len(self.full.stories) > sum(
            not s.inherited for s in self.plan.stories
        ):
            self.scope = scopes[(scopes.index(self.scope) + 1) % len(scopes)]
            self.show_plan()

    def action_reset(self):
        if not self.started:
            self.scope = "Selected"
            self.show_plan()

    def action_agent(self):
        if not self.started and not self.query(Input):
            self.mount(
                Input(
                    id="agent",
                    placeholder="Agent Model Variant · blank resets · new run only",
                )
            )
            self.call_after_refresh(self.query_one(Input).focus)

    def action_settings(self):
        if self.started or self.query(Input):
            return
        policy = self.policy
        choice = policy.choice or {}
        self.query_one("#details", Static).update(
            f"Provider Model Reasoning Iterations · {self.origin} · 0 unlimited\n"
            f"Policy caps: {policy.max_turns} turns · "
            f"{policy.timeout_seconds}s attempt · {policy.run_timeout_seconds}s run"
        )
        field = Input(
            id="settings",
            value=(
                f"{policy.provider} {choice.get('model') or '-'} "
                f"{choice.get('variant') or '-'} {policy.iterations}"
            ),
        )
        self.mount(field)
        self.call_after_refresh(field.focus)

    origin = "policy/provider defaults"

    def action_load(self):
        if not self.started:
            self.mount(Input(value=str(self.path or ""), placeholder="Local JSON plan"))
            self.call_after_refresh(self.query_one(Input).focus)

    def action_cancel(self):
        if self.query("#settings"):
            self.show_plan()
        for widget in self.query(Input):
            widget.remove()
        self.query_one(OptionList).focus()

    def on_input_submitted(self, event):
        if event.input.id == "settings":
            from dataclasses import replace

            from scout_runner.policy import choose

            try:
                agent, model, effort, limit = event.value.split()
                if not limit.isdecimal():
                    raise ValueError("Iterations must be nonnegative")
                policy = choose(
                    self.base_policy,
                    self.plan,
                    agent,
                    None if model == "-" else model,
                    None if effort == "-" else effort,
                )
                self.policy = replace(policy, iterations=int(limit))
                self.origin = "session"
            except ValueError as exc:
                self.query_one("#status", Static).update(str(exc))
                return
            self.action_cancel()
            return
        if event.input.id == "agent":
            from scout_runner.policy import choose

            parts = event.value.split()
            try:
                if len(parts) > 3:
                    raise ValueError("Expected agent model variant")
                from dataclasses import replace

                self.policy = choose(
                    replace(self.base_policy, iterations=self.policy.iterations),
                    self.plan,
                    *parts,
                )
            except ValueError as exc:
                self.query_one("#status", Static).update(str(exc))
                return
            self.action_cancel()
            self.show_plan()
            return
        if self.load_path(Path(event.value).expanduser()):
            self.action_cancel()

    def action_refresh(self):
        if self.path:
            self.load_path(self.path)

    def load_path(self, path):
        from scout_runner.stories import read_plan, select_range

        if self.started:
            return False
        try:
            full = read_plan(path)
            plan = select_range(full, self.span)
            if getattr(self.policy, "choice", None):
                from dataclasses import replace

                from scout_runner.policy import choose

                self.policy = choose(
                    replace(self.base_policy, iterations=self.policy.iterations),
                    plan,
                    **self.policy.choice,
                )
        except (ValueError, OSError) as exc:
            self.query_one("#status", Static).update(str(exc))
            return False
        self.full, self.plan, self.path = full, plan, path
        self.action_reset()
        return True

    def action_start(self):
        if not self.started and not self.query(Input):
            self.started = True
            self.exit(True)


class FailureScreen(ModalScreen):
    BINDINGS = [("escape", "dismiss", "Back"), ("y", "retry", "Retry")]

    def __init__(self, story, receipt, body):
        super().__init__()
        self.story = story
        self.receipt = receipt
        self.body = body
        self.submitted = False

    def compose(self):
        with VerticalScroll():
            yield Static(Text(self.body))

    def on_mount(self):
        self.query_one(VerticalScroll).focus()

    def action_retry(self):
        from scout_runner.evidence.completion import retry_checks

        if self.submitted:
            return
        self.submitted = True
        self.query_one(Static).update("Checking ownership and candidate…")
        self.run_worker(self.submit_retry(retry_checks))

    async def submit_retry(self, retry):
        try:
            result = await asyncio.to_thread(
                retry, self.app.workspace, self.app.run_id, self.story, self.receipt
            )
            message = f"Receipt {result}"
        except Exception:
            message = "Retry refused or incomplete · check ownership and candidate"
        self.query_one(Static).update(message)


class BatchApp(QueueApp):
    """Read-only observer of the sequential batch cursor."""

    BINDINGS = [
        ("left_square_bracket,ctrl+shift+tab", "repo(-1)", "Previous repository"),
        ("right_square_bracket,ctrl+tab", "repo(1)", "Next repository"),
        *[(str(i + 1), f"select_repo({i})", "Repository") for i in range(9)],
    ]
    DEFAULT_CSS = "#repos { height: auto; background: #254569; }"

    def __init__(self, manifest: Path):
        self.cursor = manifest.resolve().with_name(
            manifest.resolve().name + ".cursor.json"
        )
        self.batch = json.loads(self.cursor.read_text())
        if not self.batch.get("jobs"):
            raise ValueError("batch cursor lacks repository details")
        super().__init__(Path(self.batch["jobs"][0][0]), None)
        self.position = 0
        self.views = {}

    def compose(self):
        yield Static(id="repos", markup=False)
        yield from super().compose()

    def check_action(self, action, parameters):
        if action in ("repo", "select_repo", "refresh_run", "quit", "detach"):
            return True
        return (
            self.run_id is not None
            and hasattr(self, "current")
            and self.current[2]
            and action
            in (
                "back",
                "switch",
                "hide",
                "inspect_panel",
                "dashboard",
            )
            and super().check_action(action, parameters)
        )

    async def action_repo(self, delta):
        await self.action_select_repo((self.position + delta) % len(self.batch["jobs"]))

    async def action_select_repo(self, index):
        if index >= len(self.batch["jobs"]) or index == self.position:
            return
        queue = self.query_one(OptionList)
        output = self.query_one(Output)
        self.views[self.position] = (
            queue.highlighted,
            queue.scroll_y,
            output.scroll_y,
            self.detail,
            self.iterations_view,
            self.hide_closed,
            self.dashboard_open,
            output.has_focus,
            self.selections,
        )
        self.position = index
        await self.poll_queue()

    async def poll_queue(self):
        state = json.loads(self.cursor.read_text())
        if state["jobs"] != self.batch["jobs"]:
            self.exit(message="Batch repositories changed")
            return
        children = state["children"]
        results = state["results"]
        labels = []
        for i, (path, branch) in enumerate(state["jobs"]):
            status = "active" if i < len(children) else "queued"
            if i < len(results):
                status = "failed" if results[i] else "completed"
            marker = "▶" if i == self.position else " "
            labels.append(f"{marker}{i + 1} {Path(path).name} {branch} {status}")
        self.query_one("#repos", Static).update("  ".join(labels))
        root = Path(state["jobs"][self.position][0])
        child = UUID(children[self.position]) if self.position < len(children) else None
        run = None
        if child:
            try:
                run = query(root, child, None, limit=-1)
            except (ValueError, FileNotFoundError):
                pass
        identity = (root, child, bool(run))
        if identity != getattr(self, "current", None):
            self.current = identity
            self.workspace, self.run_id = root, child
            queue = self.query_one(OptionList)
            output = self.query_one(Output)
            queue.clear_options()
            output.story = None
            self.sequence = -1
            self.notice = ""
            (
                selected,
                offset,
                scroll,
                self.detail,
                self.iterations_view,
                self.hide_closed,
                self.dashboard_open,
                focused,
                self.selections,
            ) = self.views.get(
                self.position, (0, 0, 0, None, False, False, False, False, {})
            )
            if run:
                self.snapshot_data = run
                self.populate()
                if selected is not None and selected < queue.option_count:
                    queue.highlighted = selected
                self.render_panel()
                (output if focused else queue).focus()

                def restore():
                    if self.current == identity:
                        queue.scroll_to(y=offset, animate=False, immediate=True)
                        output.scroll_to(y=scroll, animate=False, immediate=True)

                self.call_after_refresh(restore)
            else:
                queue.display = True
                queue.focus()
                self.query_one("#panel").display = False
                self.query_one("#keys", Static).update("[ ] repositories · q quit")
        elif run:
            self.snapshot_data = run
            self.populate()
        self.query_one("#status", Static).update(
            f"Read only · {root} · {child or 'queued'}"
        )

    def render_panel(self):
        if self.current[2]:
            super().render_panel()
