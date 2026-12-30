"""Prompt-free setup navigation. Only confirmation invokes the installer."""

from pathlib import Path

from scout_runner.setup import validate_provider


class SetupSession:
    steps = ("workspace", "prd", "runner", "preview")

    def __init__(self, workspace, planner, installer, *, runner_only=False):
        self.planner = planner
        self.installer = installer
        self.runner_only = runner_only
        self.selected = None
        self.index = 0
        self.choices = {"workspace": Path(workspace)}
        self.defaults = {}
        self.sources = {}
        self.errors = {}
        self.deferred = set()
        self.plan = None
        self.cancelled = False

    @property
    def step(self):
        return self.steps[self.index]

    def next(self):
        self.index = min(self.index + 1, len(self.steps) - 1)

    def back(self):
        self.index = max(0, self.index - 1)

    def choice(self, key):
        return self.choices.get(key, self.defaults.get(key))

    def detect(self, key, value, source):
        self.defaults[key] = value
        self.sources[key] = source
        self.plan = None

    def edit(self, key, value):
        if key == "workspace":
            value = Path(value)
        if self.choices.get(key) != value and key in ("workspace", "prd"):
            self.choices = {"workspace": self.choices["workspace"]}
            self.defaults.clear()
            self.sources.clear()
            self.errors.clear()
            self.deferred.clear()
        self.plan = None
        self.errors.pop("preview", None)
        self.errors.pop(key, None)
        self.choices[key] = value
        self.deferred.discard(key)
        if key == "provider" and value is not None:
            try:
                validate_provider(value)
            except ValueError as error:
                self.errors[key] = str(error)

    def defer(self, key):
        self.edit(key, None)
        self.deferred.add(key)

    def preview(self, *, staged_policy=None):
        self.plan = None
        self.errors.pop("preview", None)
        if self.errors:
            raise ValueError(next(iter(self.errors.values())))
        options = dict(
            prd=self.choice("prd"),
            draft=self.choice("verification") or self.choice("runner-draft"),
        )
        if staged_policy:
            options["staged_policy"] = staged_policy
        if self.runner_only:
            options["runner_only"] = True
        if self.selected is not None:
            options["selected"] = self.selected
        try:
            self.plan = self.planner(self.choice("workspace"), **options)
        except (ValueError, OSError, RuntimeError) as error:
            self.errors["preview"] = str(error)
            raise
        return self.plan

    def cancel(self):
        self.cancelled = True
        self.plan = None

    def confirm(self):
        if self.cancelled or self.plan is None:
            raise RuntimeError("Preview an active setup before confirming")
        return self.installer(self.choice("workspace"), self.plan, self.plan)
