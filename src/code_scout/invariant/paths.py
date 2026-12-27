from pathlib import PurePosixPath, PureWindowsPath


def relative_path(value: str) -> PurePosixPath:
    if (
        not isinstance(value, str)
        or not value
        or "\\" in value
        or "\0" in value
        or PureWindowsPath(value).anchor
        or ".." in value.split("/")
        or str(PurePosixPath(value)) != value
    ):
        raise ValueError(f"Invalid relative path: {value!r}")
    return PurePosixPath(value)
