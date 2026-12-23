---
name: factory-impact
description: Review the downstream effects of an explicitly staged, branch-base, or retained checkpoint change and probe its most consequential safety assumption.
license: MIT
---

Return a Markdown impact report in chat in audit mode. Keep the reviewed workspace, index, checkpoints and policy read-only. Resolve the requested comparison before interpreting a changed line.

| Requested scope | Evidence to record |
| --- | --- |
| Staged | Identify the repository, HEAD (empty tree on an unborn branch), and index tree or per-path blob IDs. Read the cached diff and index blobs, including callers. A partially staged path has a separate working copy. |
| Branch against a named base | Resolve the local base ref and HEAD to commits. Record both and their merge base. Compare that merge base to HEAD, reading callers at the selected revision. Stop for an ambiguous or missing base. |
| Retained task or session | Read the named change or session and its recorded run evidence. Match owner, run scope, checkpoint IDs and per-member repository identities. Compare task-before to candidate for a story, session-initial to candidate for cumulative impact. Report missing captures or bytes as gaps. |

Trace each material changed symbol through the caller to an observable consumer outcome. Cite paths, symbols and comparison side for each step, including data formats, readers in other services and dynamic dispatch where relevant. Check an existing graph's repository, extraction coverage, freshness and blob match before relying on an edge. Record inferred links, unresolved mappings and traversal bounds. An empty search establishes only what that search returned.

State the single assumption whose failure would most change the review. Specify an input and expected consumer result that could falsify it. Materialize the exact candidate and dependencies in disposable storage and attempt a bounded local probe through the caller. Record candidate identity, command, input, exit status, observed result and scope. If the bytes, dependencies or safe execution environment are unavailable, record the attempted step, blocker and remaining question. Leave fixes and policy changes to the admitted writer.

In the report give the comparison, cited downstream path, safety assumption, proof observation, remaining risks and recommended checks. For each suggested test identify the supporting caller link or naming inference. Report gate execution only from a matching receipt with its command and outcome. A local probe measures its stated case only.
