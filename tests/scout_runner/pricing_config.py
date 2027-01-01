SAMPLE = """
version = 1
provider = "codex"
workers = 1
max_turns = 3
timeout_seconds = 1200
run_timeout_seconds = 5400
skills = ["runner-story"]

[verification]
policy = "verification.toml"
profile = "backend"
review = "advisory"

[repositories]
app = "."

[providers.codex]
executable = "codex"

[providers.claude]
executable = "claude"

[providers.dsh]
executable = "dsh"

[stories.US-001]
editable = ["src/pricing/", "tests/pricing/"]
providers = ["codex", "dsh", "claude"]
criteria = [["pricing-regression"], ["typecheck"]]
"""
