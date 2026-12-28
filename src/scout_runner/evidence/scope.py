"""Validate both sides of a Scout task window."""

from pathlib import Path

from code_scout.verification.contracts import MemberRole, WorkspaceCheckpoint
from scout_runner.policy import Policy, Scope, resolve


def check_scope(
    policy: Policy,
    scope: Scope,
    before: WorkspaceCheckpoint,
    after: WorkspaceCheckpoint,
    protected: tuple[Path, ...],
) -> None:
    roots = dict(policy.repositories)

    def inventory(snapshot: WorkspaceCheckpoint):
        return {
            (member.id, file.path): file
            for member in snapshot.members
            for file in member.files
        }

    if before.workspace_files != after.workspace_files:
        raise ValueError("protected workspace input changed")
    roles = {member.id: member.role for member in before.members}
    if roles != {member.id: member.role for member in after.members}:
        raise ValueError("repository ownership changed")
    initial = inventory(before)
    current = inventory(after)
    for key in initial.keys() | current.keys():
        if initial.get(key) == current.get(key):
            continue
        owner, name = key
        if owner not in roots or roles[owner] is not MemberRole.EDITABLE:
            raise ValueError(f"protected repository: {owner}")
        root = roots[owner]
        for path in (root / name, resolve(root, name, "scope")):
            if ".evidence-scout" in path.relative_to(root).parts[:-1]:
                raise ValueError(f"reserved state: {path}")
            if any(path.is_relative_to(item) for item in (*protected, policy.policy)):
                raise ValueError(f"protected input: {path}")
            if not any(path.is_relative_to(item) for item in scope.editable):
                raise ValueError(f"outside scope: {path}")
