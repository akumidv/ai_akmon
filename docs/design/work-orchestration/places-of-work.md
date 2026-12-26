# B9 — Places of work: where a writer works and how writers are kept apart

> Block of the [work-orchestration track](README.md) · ergon **A98** · specification
> [places-of-work.spec](../../specs/work-orchestration/places-of-work.spec.md) · decision:
> [ADR 0029/D13](../../adr/0029-ergon-athlos-step-one-method-of-work.md#d13--work-stays-inside-the-project-and-a-tree-has-one-writer).

## 1. The problem

- A Qwen Code session stopped several times at a question about a write to `~/.tmp` and waited for the developer
  (M275). Its brief had sent it there. The rule that scratch stays inside the project (ADR 0028/D07) existed only in
  a record: no rule text, no check of a brief and no guard carried it.
- `route send --writes` asks for a job worktree even when one writer works and nobody else does. The worktree then
  costs a branch, an install of the dependencies and a carry, and keeps nothing apart.
- Nothing says who may write in the main checkout when several sessions are open in it.

## 2. Where things go

| What | Where |
|---|---|
| tracked edits | the tree the writer was given, §3 |
| scripts, scratch projects, raw output | `.tmp/<task>/` of that tree; its writer removes it |
| brief, report, remarks, material for a successor | the ergon, `<dev root>/.ergon/…` of the main checkout |
| leases, peers, cards, assignments | `<dev root>/.local/` of the main checkout |
| temporary folders a test runner makes for itself | the system's temporary folder; `TMPDIR` is left alone (M274) |

## 3. Which tree

| Who writes at the same time | Tree |
|---|---|
| one session, one subagent, or one dependent session; one portion | the current tree |
| one writer, several accepted portions | a worktree, one commit for each accepted portion |
| two or more | a worktree each |
| the tree holds changes of somebody else | a worktree |
| a headless launch that writes, an autonomous run | a worktree |

- Worktrees are the harness's where it makes them inside the project, else `.worktrees/<ergon>-<name>.<n>/` (D06).
- Several subagents that write at once each get one: by the harness's own isolation where it has it, else the head
  makes it and names it in the brief.
- Dependencies are installed in the worktree, never linked from another tree: an install through a link empties the
  other tree's folder.
- The same holds for the Python environment: the main checkout's one has akmon installed from the main checkout, so tests
  run with it in a worktree can import the main checkout's `src/` and `common/` and judge the wrong code.

## 4. The lease of a tree

The athlos lease already names a tree in its `worktree` field, so it is the tree's lease too, and the main checkout
is a tree like the others. What is added:

- **One live lease for a tree.** `park hold` refuses a tree that another live lease names, and names its holder.
- **A tree with changes nobody claims.** Taking the lease of the main checkout with uncommitted changes in it is
  refused, naming the paths and the worktree to make. `--own-changes` is the word of a session that made them itself.
- **Work with no athlos** takes the tree alone: `park hold --tree`, one file of the same format,
  `<dev root>/.local/tree/HOLDER`.
- **`route send --writes`** accepts a job worktree or the main checkout, whichever the sender holds. The brief's
  worktree field names it either way. The launch layer's rule for headless launches does not change (ADR 0034/D09).

While an assignment that writes is open the head does not write in its tree. This is a rule of conduct: the guard of
§5 sees a write's path, not whose turn it is.

## 5. The guard

`writes.inside-project`, on the event before a write or an edit tool:

- the target is resolved with its links; inside the repository's main checkout or one of its worktrees → passes;
- an allowed outside folder → passes. The list is data: the harness's own folders (its memory and plans), then
  `[write] outside` in the project's `.akmon.toml` and in the developer's local overlay;
- anything else → denied, with one line that names `.tmp/<task>/` of the current tree and the setting that allows a
  folder.

**Gaps, stated:** a write made by a shell command is not seen; a harness that lacks the event has the text only. Each
harness is probed before its adapter is relied on: whether the event comes before the harness's own question is the
load-bearing fact.

## 6. The text

One bullet in the common guardrail, and the same fact where a delegate and the head read their rules, inside the caps
of the starting context. The brief check refuses a Scope that names a path outside the project.

## 7. Decisions taken

| Code | Decision | Record |
|---|---|---|
| **D-PLACE-RULE** | (a) everything inside the project; one writer in the current tree, several in worktrees | ADR 0029/D13 |
| **D-PLACE-PORTIONS** | (b) one portion in the current tree, several in a worktree with a commit each | ADR 0029/D13 |
| **D-PLACE-GUARD** | (b) the text, the brief check, and a hook in every session with a list of allowed folders | ADR 0029/D13 |

## 8. Open

- Whether the event before a write fires ahead of the harness's own question in Claude Code, Codex and Qwen Code: the
  first step of A98.2.
