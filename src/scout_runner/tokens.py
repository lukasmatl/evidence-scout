"""Normalize reported provider counts without estimating missing usage."""

from collections import defaultdict

_FIELDS = {
    "input": ("input_tokens", "inputTokens", "prompt_tokens", "promptTokens"),
    "output": (
        "output_tokens",
        "outputTokens",
        "completion_tokens",
        "completionTokens",
    ),
    "total": ("total_tokens", "totalTokens"),
}


def counts(usage):
    data = usage if isinstance(usage, dict) else {}

    def read(names):
        for name in names:
            value = data.get(name)
            if type(value) is int and value >= 0:
                return value
        return "unknown"

    result = {key: read(names) for key, names in _FIELDS.items()}
    if result["total"] == "unknown" and "unknown" not in (
        result["input"],
        result["output"],
    ):
        # Claude reports cache reads/writes separately. Codex cached_input_tokens
        # is already included in input_tokens.
        result["total"] = result["input"] + result["output"]
        for key in ("cache_read_input_tokens", "cache_creation_input_tokens"):
            value = read((key,))
            if isinstance(value, int):
                result["total"] += value
    return result


def reported_usage(data):
    return {
        key + "_tokens": value
        for key, value in counts(data).items()
        if isinstance(value, int)
    }


def by_story(turns):
    grouped = defaultdict(list)
    for turn in turns:
        grouped[turn["story_id"]].append(turn["tokens"])
    result = {}
    for story, rows in grouped.items():
        summary = {"attempts": len(rows), "partial": False}
        for key in _FIELDS:
            values = [row[key] for row in rows if isinstance(row[key], int)]
            summary[key] = sum(values) if values else "unknown"
            if values and len(values) < len(rows):
                summary["partial"] = True
        result[story] = summary
    return result
