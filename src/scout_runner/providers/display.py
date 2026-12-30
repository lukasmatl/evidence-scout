"""Public provider activity only. Keep protocol bookkeeping out of the transcript."""


def describe(item):
    kind = item.get("type")
    if kind in ("reasoning", "thinking", "redacted_thinking"):
        return
    if kind == "command_execution":
        command = item.get("command")
        if isinstance(command, str):
            yield "$ " + command
        output = item.get("aggregated_output")
        if isinstance(output, str) and output.strip():
            yield output.rstrip()[:1500] + (
                " … [truncated]" if len(output) > 1500 else ""
            )
        if item.get("exit_code") is not None:
            yield f"Exit {item['exit_code']}"
    elif kind == "file_change":
        changes = item.get("changes")
        if isinstance(changes, list):
            for change in changes:
                if isinstance(change, dict) and change.get("path"):
                    yield f"{change.get('kind', 'edit')} {change['path']}"
    elif kind in ("tool_use", "tool", "mcp_tool_call", "collab_tool_call"):
        args = item.get("input")
        name = item.get("name") or item.get("tool") or "Tool"
        if isinstance(args, dict):
            if isinstance(args.get("command"), str):
                yield "$ " + args["command"]
                return
            name = f"{name} {args.get('file_path', '')}".strip()
        yield str(name)
    elif kind == "web_search":
        yield f"Search {item.get('query', '')}"
    elif isinstance(item.get("text"), str):
        yield item["text"]
    elif kind == "error" and isinstance(item.get("message"), str):
        yield item["message"]


def transcript(record, event):
    item = record.get("item")
    message = record.get("message")
    if isinstance(item, dict):
        yield from describe(item)
    elif record.get("type") == "assistant" and isinstance(message, dict):
        blocks = message.get("content")
        if isinstance(blocks, list):
            for block in blocks:
                if isinstance(block, dict):
                    yield from describe(block)
    else:
        yield from describe(record)
    if event.value != "progress":
        yield event.value
