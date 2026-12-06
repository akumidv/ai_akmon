# B2 — Sessions and checkpoints

> Block of the [work-orchestration track](README.md) · ergon **A86** · specification
> [sessions-and-checkpoints.spec.md](../../specs/work-orchestration/sessions-and-checkpoints.spec.md) · decisions:
> [ADR 0034/D14](../../adr/0034-work-orchestration.md), §7.

## 1. The problem

A session loses its direction three ways: the context is compacted, the usage limit ends it, or the
work moves to a fresh session — on the same harness, or another harness or model. akmon keeps
direction only per **ergon**: the park note (ADR 0028) is written by a command, keyed by the unit,
and nothing reads it back after a compaction. Work outside an ergon keeps nothing at all; the owner
restates the direction by hand.

A long orchestration in another project shows the pattern that works and its weak spots. The owner
asked to "save the checkpoint" some twenty times across thirty-five compactions; every stage
session kept its own checkpoint, named in its brief; a new session started from "continue the
checkpoint …". The weak spots: one append-only file grew to 120 KB, its first ninety lines described
a state long gone, a reader had to find the last "resume here" by eye, and decisions were copied
into four files.

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| the park note of a unit, its resume view, the holder lease (the only session-keyed record) | ADR 0028/D03–D11 | `tools/park/park.py` — `render_note`, `render_resume`, `acquire_lease` |
| a session-keyed active-kit digest returned after compaction | ADR 0028/D06 — **designed, not built** | — |
| `SessionStart` fires on `startup`, `resume`, `compact`; injected text is re-emitted each time | M204, M218, M246 (Claude Code); M66 (Codex) | `hooks/hook_core.py` |
| a stage's brief, the answers per session, the disposition | ADR 0031/D09 | `briefs/<stage>/` in an ergon |
| `HANDOFF.md`, `prompt.txt` | legacy (ADR 0021), still in older ergons | — |
| open: re-inject on compaction (C146), one hand-over record (A66), park before context runs out (A67), a fresh session at a new task (A21) | A59 | `meta/TASKS.md` |

## 3. The design

### 3.1 Four records, four words

| Record | Keyed by | Says | Written by | Replaces |
|---|---|---|---|---|
| **checkpoint** | a session | where this session works, what it decided, what is open, what is next, how to continue | the session itself | the "resume here" habit; `HANDOFF.md` and `prompt.txt` are not written for new work (old ergons keep theirs, unmigrated) |
| **brief** | a stage (a work item) | what one session or delegate is asked to do | the orchestrator | ADR 0031's `BRIEF.md` (same file, one contract) |
| **report** | a stage | what came back | the stage session | ADR 0031's `answers/<session>.md` (same file, one contract) |
| **park note** | a unit (ergon, athlos) | the unit stopped, and who may take it | `park` | unchanged; `RESUME.md` stays its generated view |

A checkpoint is the **session's** record and a park note the **unit's**: a session holding an athlos
writes both, and neither copies the other — the checkpoint names the unit, the roll-up (B3) joins
them.

### 3.2 The checkpoint's shape

One Markdown file with a **machine header** in the format the park note already uses (a fenced
block of `key: value` lines, list values comma-separated), and a short body for the reader:

```
session:   claude-4f2a9c1e
harness:   claude
model:     opus@high
role:      orchestrator
style:     controlling
actor:     developer
unit:      A85.2
parent:    —
worktree:  .worktrees/A85-launch.1
branch:    _aitna/A85-launch.1
base:      cf6bd16
brief:     meta/.ergon/A85-launch/briefs/2/BRIEF.md
report:    —
state:     working            # working · waiting-owner · parked · done
next:      run the live launch on pi, then write the report
```

Body, in this order and nothing else: **Goal** (one line) · **Decisions** (one line each: code →
answer → where it is recorded) · **Open** (codes) · **Next** (the step, its command) · **Continue**
(the harness-neutral prompt a new session starts from).

- **Rewritten, not appended.** The checkpoint is the current state; history is the record each
  decision line points to. A body over its size cap (60 lines) is refused by the writer with the
  sections that are over.
- **What git knows is not written.** Changed paths, commits, ahead/behind and carried-or-not are
  read from the worktree and the branch against `base` by the roll-up, so they cannot drift.
- **No date.** Order is the file's own state; the session id is the key.
- **One writer.** Only the session writes its checkpoint; a delegate that edits another session's
  checkpoint is refused. Until A86.2 the writer names itself (`--writer`, checked against the header's
  session), which catches a mistake but not a writer posing as another session; A86.2's hook passes the
  session id the harness gives it, and only that proves who writes (D-A86-WRITER (a)).

### 3.3 Where it lives — in the work layer, beside its unit

`.local/` is the user's local data; the checkpoint is a record of **work**, so it lives in the work layer,
`<dev root>/.ergon/`, resolved through the **main checkout** (`git_common_root`) like every ergon, so a session
in a job worktree writes where the orchestrator reads.

| The session | Its checkpoint |
|---|---|
| holds a unit (an ergon or one of its athloses) | `.ergon/<ergon>/sessions/<session>.md` |
| holds no unit — ad-hoc work, a question, a review outside any ergon | `.ergon/sessions/<session>.md` — a folder the ergon lister never reads as an ergon (its name has no `<id>-` prefix) |
| moves to another unit mid-session, or its ad-hoc work becomes an ergon | **moves with it**: the old file is rewritten once with `state: moved` and `next:` the new path; the new file is written beside the new unit with `parent:` the old path. One session, a chain of files — the same chain a new session makes with `checkpoint continue` |

- **One live file per session.** Every file but the newest of a session carries `state: moved` or `done`; the
  writer refuses a second live one. After a compaction the hook finds the live file of its session id by one glob
  over `.ergon/*/sessions/` and `.ergon/sessions/`.
- **An athlos change inside one ergon** is not a move: the file stays, its `unit:` field changes.
- **Rows stay in `.local/`.** Evaluation rows, outcome rows and the decision module's raw store are local data of
  this checkout, not records of work; only the checkpoint moved into `.ergon/`.
- **Ad-hoc checkpoints are swept, never deleted unasked:** `checkpoint list --stale` names ad-hoc files whose
  state is `done` or `moved`; the developer removes them.

### 3.4 When it is written

- On the owner's word ("save the checkpoint") — always.
- By the session, after a meaningful result or decision, before it waits for the owner, at the end
  of a stage, and before it hands work over (§3.6).
- **Before the context runs out:** at a fill threshold the session is told once to write it (C146's
  fill reading); where a harness fires a pre-compaction event, that event carries the same reminder
  — used only after a probe (the agent-harness profile).

### 3.5 How it comes back

- **After a compaction or a resume:** the `SessionStart` hook (source `compact` or `resume`) looks
  up the checkpoint of this session id and injects a digest — the header's `unit`, `state`, `next`
  and the **Open** codes, at most 30 lines. M246 shows the hook's text is re-emitted on every source,
  so the carrier is measured on Claude Code; Codex is measured for the event (M66), the injection is
  probed before it is relied on.
- **In a new session:** `checkpoint continue <session>` prints the **Continue** prompt and writes the
  new session's checkpoint with `parent:` set — the chain of sessions is a chain of files.

### 3.6 Moving work to another session, harness or model

The hand-over is always the same pair (ADR 0034/D12): the **checkpoint** the receiver starts from
and the **report** it returns. `checkpoint hand-over <session> --to <target>`:

- `--to claude:opus` (a developer-started session) prints the Continue prompt for the developer to
  paste — the controlling style's way;
- `--to pi:<model>@high` or `--to codex:sol` passes the Continue prompt as the brief to B1's launch
  layer — read-only, or in the unit's worktree when the work writes;
- `--to <live session>` sends it through the harness's session-messaging carrier, where measured.

The receiving session writes its own checkpoint (`parent:` the sender) and its report; the sender's
checkpoint records the hand-over in **Next**. Moving to another model on the same harness is the
same act with another target.

### 3.7 The brief and the report — the two contracts

**Brief** (the orchestrator writes; one per stage) — one task contract (D-BRIEF-SHAPE (a)), its sections in
this order:

| Section | What it holds |
|---|---|
| **Goal** | one to three lines: the result, with its measure where there is one |
| **Sources** | every carrier of a decision the stage relies on, with its status and its pin: an ADR block (`path § Dnn`, accepted or proposed), a design or a plan at `path@commit`, a review, an attachment (read, its gist in one line). Only what the stage would not find, or would not go and look for, by itself; a reference that does not resolve is not a source |
| **Scope** | role and start commit; repository, branch, worktree, the checkpoint path the stage keeps; the paths it owns and the exact values; the paths it must not touch |
| **Out of scope** | what the stage leaves alone, and where it goes instead |
| **Working shape** | each assumption the work rests on, with the task or measurement that checks it (a peira line, `H: … · bar: …`); two or three canonical examples rather than a list of edge cases |
| **Decided** | what is not re-decided: each with its code and its ADR block, never a date |
| **Open** | `D-…: the question — who answers — what the stage does until it is answered`; none without that default |
| **Do** | numbered |
| **Done when** | the accept-when — the athlos's scenario ids — and each gate as `command → expected result`; the tests, each failing before the change |
| **Report** | the report's contract, below |

**The cold-start test:** a session that never saw the conversation can act on the brief alone; a brief that
needs the conversation is rewritten, not explained in a follow-up. Read as SMART: *specific* is Goal and Scope,
*measurable* is Done when, *assignable* is one worktree, one branch and one carry with no Open lacking a default,
*relevant* is Sources, and *time* lives in a tracker's fields, never in the text. The same sections, made
portable, describe a task in an external tracker ([pipelines/tasks.md](../../../pipelines/tasks.md) § A task in an
external tracker, D-BRIEF-TRACKER (a)).

**Ready and done.** An athlos is *ready* when its specification is accepted, its steps are its scenario ids, the
athloses it comes after are done and its paths are declared — `park hold` checks it ([spec-notation](spec-notation.md)
R6.7); a brief is ready when every Open carries its default and every source resolves (R7 below). It is *done*
when its accept-when is green, its gates pass and its carry is confirmed by code.

**Report** (the stage writes): files changed · public signatures changed · tests changed · the
accept-when criteria, each with its status and its test · decisions the stage took inside the spec ·
out-of-scope findings, each with a proposed route (later stage, separate task, rejected) · gates
with exit codes · the commit · a short section **for the orchestrator**. The route of each finding
is the orchestrator's decision — the decision point `finding.route` (B4).

## 4. Grounds

**Session-keyed, not unit-keyed.** Direction is lost by a session, not by a unit: a compaction hits
the session, and ad-hoc work has no unit. *Rejected:* only the park note — it covers neither.

**Rewritten state, linked history.** The append-only checkpoint grew stale at the top and copied
decisions into four files. *Rejected:* append-only.

**Git facts read, not written.** A list of changed paths written by a model drifts from the branch.
*Rejected:* a "files changed" section in the checkpoint.

**One hand-over shape for every target.** Another session, another harness and another model differ
only in the carrier; the receiver always starts from a file and returns a file.

## 5. What it takes from A59

A59 keeps the ergon and the park note. This block takes the session side (D-B2-A59 (a)): **C146** (re-inject on
compaction), **A66** (one hand-over record — the checkpoint and the report), **A67** (write before the context runs
out) and **A21** (a fresh session at a new task — the Continue prompt). `HANDOFF.md` and `prompt.txt` are not
migrated (D-B2-NAMES (a)): no project outside akmon uses ergons yet, so old ergons keep theirs and new work writes
the four records only.

## 6. Grounds for its place in the trunk

The trunk (track README) needs the stage to keep its own checkpoint and return a report: without
them the orchestrator would see the launch in B1 but not where it worked or what it changed.

## 7. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-B2-HOME** | (b) in the work layer `.ergon/`, not `.local/`; a home for ad-hoc work and a move rule designed (§3.3) | ADR 0034/D14 |
| **D-B2-NAMES** | (a) the four words; old `HANDOFF.md` and `prompt.txt` are not migrated | ADR 0034/D14 |
| **D-B2-A59** | (a) C146, A66, A67 and A21 move to this block | `meta/TASKS.md` |
| **D-B2-PRECOMPACT** | (a) probe a pre-compaction event per harness and use it where it fires | ADR 0034/D14 |
| **D-BRIEF-SHAPE** | (a) the brief is one task contract — Goal, Sources, Scope, Out of scope, Working shape, Decided, Open with its default, Do, Done when as command → result, Report; ready and done defined | ADR 0034/D14 (amended), §3.7 |
| **D-A86-WRITER** | (a) the writer names itself with `--writer` until A86.2; the hook then supplies the harness's session id, the only proof of who writes | §3.2 |
| **D-BRIEF-TRACKER** | (a) the same sections, portable, for a task in an external tracker: prose now, the check after a measured sample (C229) | ADR 0034/D14 (amended), `pipelines/tasks.md` |
