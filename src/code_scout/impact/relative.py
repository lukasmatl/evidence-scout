"""Conservative one-hop TypeScript evidence from immutable Git objects."""

import re
from pathlib import Path
from posixpath import dirname, normpath

from code_scout.evidence.assessment import assess_legacy_evidence

from .git import _git_output
from .paths import (
    ImpactCertainty,
    ImpactEntity,
    ImpactPath,
    ImpactRelationship,
    ImpactSeed,
    SourceCitation,
)

IMPORT = re.compile(
    r"""\s*import\s*\{\s*(\w+)(?:\s+as\s+(\w+))?\s*\}\s*from\s*['"](\.{1,2}/[\w./-]+)['"];?\s*"""
)
EXPORT = re.compile(r"\s*export\s+(?:const|function)\s+(\w+)\b")


def relative_paths(selection, freshness):
    changed = {
        f.new_path: f
        for f in selection.files
        if f.new_path and f.new_path.endswith(".ts")
    }
    if not changed:
        return
    root = Path(selection.repository.root)

    def read(*args):
        return _git_output(
            root,
            ["--no-replace-objects", "--no-lazy-fetch", *args],
            failure="Cannot read selected tree",
            hint="Check local Git objects.",
        )

    commit = (
        None
        if selection.comparison.mode == "staged"
        else selection.comparison.new.commit
    )
    listing = (
        read("ls-tree", "-rzl", commit) if commit else read("ls-files", "--stage", "-z")
    )
    entries = listing.split(b"\0")
    if len(entries) > 2001:
        return
    files = {}
    for entry in entries[:-1]:
        meta, name = entry.split(b"\t", 1)
        fields = meta.split()
        if fields[0].startswith(b"100"):
            files[name.decode(errors="surrogateescape")] = fields[
                2 if commit else 1
            ].decode()
    sources = {}
    for path, oid in files.items():
        if not path.endswith(".ts"):
            continue
        if len(sources) >= 128:
            return
        if int(read("cat-file", "-s", oid)) > 65536:
            continue
        content = read("cat-file", "blob", oid).decode(errors="replace")
        if any(token in content for token in ("/*", "`")):
            continue
        sources[path] = content.splitlines()
    for path, lines in sources.items():
        for line, statement in enumerate(lines, 1):
            match = IMPORT.fullmatch(statement)
            if not match:
                continue
            name, alias, spec = match.groups()
            target = normpath(dirname(path) + "/" + spec if dirname(path) else spec)
            candidates = (
                {target}
                if target.endswith(".ts")
                else {
                    target + ext
                    for ext in (
                        ".ts",
                        ".tsx",
                        ".d.ts",
                        ".js",
                        "/index.ts",
                        "/index.tsx",
                    )
                }
            )
            hits = candidates.intersection(files)
            if len(hits) != 1:
                continue
            producer = hits.pop()
            change = changed.get(producer)
            if not change or files[producer] != change.new_blob:
                continue
            for number, code in enumerate(sources.get(producer, ()), 1):
                export = EXPORT.match(code)
                if (
                    not export
                    or export[1] != name
                    or not any(
                        r.start_line <= number <= r.end_line for r in change.new_ranges
                    )
                ):
                    continue
                call = re.compile(
                    r"(?:\s*console\.log\(\s*|\s*|\s*return\s+)"
                    + re.escape(alias or name)
                    + r"\s*\("
                )
                for use, text in enumerate(lines[line:], line + 1):
                    if call.match(text):
                        yield _path(
                            selection.repository.id,
                            producer,
                            files[producer],
                            number,
                            name,
                            path,
                            files[path],
                            line,
                            use,
                            alias or name,
                            freshness,
                        )
                        break


def _path(
    repo, producer, source, number, name, path, blob, line, use, local, freshness
):
    seed = ImpactSeed("symbol", f"{source}:{number}", name, producer, number, number)
    dependency = ImpactEntity("symbol", seed.id, name, producer, number, number)
    consumer = ImpactEntity("file", f"{blob}:{line}:{use}", local, path, line, use)
    citations = tuple(
        SourceCitation(repo, p, n, n)
        for p, n in ((producer, number), (path, line), (path, use))
    )
    ids = (source, blob)
    engines = ("git-typescript",)
    certainty = ImpactCertainty.INFERRED
    assessment = assess_legacy_evidence(
        {}, extractor_provenance=engines, certainty="inferred"
    )
    edge = ImpactRelationship(
        f"{seed.id}:{consumer.id}",
        dependency,
        consumer,
        "imports",
        consumer,
        dependency,
        certainty,
        assessment,
        (),
        ids,
        citations,
        engines,
    )
    return ImpactPath(
        seed,
        consumer,
        (edge,),
        certainty,
        assessment,
        (),
        ids,
        citations,
        engines,
        freshness,
        (),
    )
