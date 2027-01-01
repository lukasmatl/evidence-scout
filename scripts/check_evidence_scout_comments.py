import os
import sys
import tokenize
from pathlib import Path


def main() -> int:
    failed = False

    def report(error: Exception) -> None:
        nonlocal failed
        print(error, file=sys.stderr)
        failed = True

    for root in ("src", "tests"):
        for directory, _, files in os.walk(root, onerror=report):
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                path = Path(directory, name)
                try:
                    with path.open("rb") as source:
                        for token in tokenize.tokenize(source.readline):
                            if token.type in (tokenize.COMMENT, tokenize.ERRORTOKEN):
                                reason = (
                                    "comment"
                                    if token.type == tokenize.COMMENT
                                    else "invalid token"
                                )
                                line, column = token.start
                                print(
                                    f"{path}:{line}:{column + 1}: {reason}",
                                    file=sys.stderr,
                                )
                                failed = True
                except (
                    OSError,
                    SyntaxError,
                    UnicodeError,
                    tokenize.TokenError,
                ) as error:
                    report(ValueError(f"{path}: {error}"))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
