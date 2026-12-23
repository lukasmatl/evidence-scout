"""Stable native CLI result envelope."""

EXIT_STATUS = {
    64: "invalid-invocation",
    5: "recovery-required",
    2: "rejected",
    4: "rejected",
    3: "needs-input",
    1: "degraded",
    0: "completed",
}


def diagnostic(code, message, exit_code=2):
    return {"code": code, "message": message, "exitCode": exit_code}


def command_result(command, phase, diagnostics):
    exit_code = next(
        (
            code
            for code in EXIT_STATUS
            if any(item["exitCode"] == code for item in diagnostics)
        ),
        0,
    )
    return {
        "schemaVersion": 1,
        "command": command,
        "phase": phase,
        "status": EXIT_STATUS[exit_code],
        "exitCode": exit_code,
        "diagnostics": diagnostics,
        "writeSet": [],
    }
