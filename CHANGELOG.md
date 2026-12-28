# Changelog — akmon

Consumer-facing release notes for the **akmon standard** (repo `ai_akmon`, mounted as
`_aitna/akmon/`). It tells a consuming project *what changed and whether it breaks them* before
they bump the pin. Convention ([ADR 0001](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0001-release-and-roles-model.md)):

- **Versioning `v0.x.y`** while pre-1.0 — bump `x` for a **breaking** change to layout, required
  files, runtime compatibility, or a role/pipeline contract; bump `y` for minor/patch.
- Entries are grouped **Added / Changed / Fixed / Breaking**; every `consumer-visible`,
  `migration`, or `breaking` change gets a line. `internal` changes need no entry.
- A `Breaking`/`migration` line is a consumer's **re-attach checklist item** (the bump procedure
  in [BOOTSTRAP.md](BOOTSTRAP.md) diffs the version window and walks them), so write each as
  something a consumer can *verify and act on* — name the file/path/contract that moved — not just
  *read*. The procedure lives in BOOTSTRAP; this changelog stays the record of *what changed*.
- **No dates** — the git tag is the timeline ([tasks](pipelines/tasks.md) §No dates).

## Unreleased

### Breaking
- **The owner-dialogue rules reach only the session the owner attends (A49).** `rules/collaboration.md`
  and `rules/templates.md` left the `akmon:imports` region of `AGENTS.md`; the session-start hook now
  delivers them to an attended developer session, and `rules/unattended.md` — the new rules for a
  delegate and an autonomous run (finish rather than stop to ask, report to the head) — to every other
  session and, through a new `subagent-start` hook, to each subagent. The guardrail's Role declaration
  moved to `rules/collaboration.md`, and Analysis before mutation keeps one rule for every audience.
  Check: run `akmon sync` (it rewrites the region, wires `SubagentStart` for Claude Code and Codex
  and writes `QWEN.md`), drop any hand-written import of the two files, and re-trust the changed Codex
  hook groups. On Codex a new `spawn-guard` (PreToolUse on `collaborationspawn_agent`) starts every
  subagent with `fork_turns: "none"`, so a child does not inherit the head's dialogue rules.
- **The second opinion is chosen by model priors from one `providers` table (C162, C163,
  [ADR-0024](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  Retired, each refused with a named error that quotes the file carrying it: in the routing
  overlay `<aitna>/model-routing.json`, `second_opinion_policy.diversity_ladder` and a vendor's
  `second_opinion` object; in `model-routing.local.json`, `second_opinion_provider` and
  `second_opinion_fallback_model`. Check: replace the first two with a `providers` row per
  carrier and a `second_opinion_policy.ladder` of carrier ids (`claude`, `codex`, `qwen`,
  `opencode`, `pi` ship), delete the two local keys and re-run `model_routing/init`; `akmon verify`
  names the file and key that remain. The report directory is now the carrier's own,
  `.<carrier>/second-opinion/` (it was swapped between `claude` and `codex`); add the new ones to
  your ignore list.

### Added
- **`akmon tool spec verify <athlos>` runs the tests of an athlos's scenarios (C254, A89.6).** Each `unit` test a
  step's scenario names is run through the project's runner, `[test].runner` of the record, one run per scenario;
  each step is reported `pass`, `fail` (the command and the tail of its output under it), `missing`, `open` or
  `not run` (a `twin`, `conf` or `live` reference, with the reason; a free-text step). Exit 1 when a checked step
  fails or misses its test, 2 when the record names no runner or one that cannot be read. Both CLIs answer alike.
- **A tree has one writer: `park hold` takes the tree with the athlos (C257, [ADR-0029/D13](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0029-ergon-athlos-step-one-method-of-work.md)).**
  `akmon tool park/park hold --tree` (both CLIs) takes the main checkout for work with no athlos, one lease file
  `<dev root>/.local/tree/HOLDER`; `release --tree` drops it. `--own-changes` says that the uncommitted changes in
  the tree are the session's own. Check: `akmon tool park/park hold --tree`, then `release --tree`; your ignore list
  already covers `.local`.
- **A brief can be handed to another live session (A85.3, [ADR-0034/D22](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0034-work-orchestration.md)).**
  `akmon tool model_routing/route` (both CLIs) sends one line naming the brief to a peer the developer enrolled
  (`enroll`, or `open`, which starts the session first) and takes its answer as a report file: `send`, `status`,
  `wait`, `accept`, `return` (two rounds at most), `release`. The line goes by the highest of four channels the
  peer has — the harness's own session message, the terminal wrapper `hc`, an inbox folder, a manual paste — and
  steps down when one is unavailable or unacknowledged; the manual paste is always there. In the `controlling`
  work style nothing is sent without `--confirmed`, and an `autonomous` run is refused. Check: `akmon tool
  model_routing/route peers`; records live under `<dev root>/.local/route/`, which your ignore list already
  covers with `.local`.
- **A dependent session keeps its card and carries the developer's word (A85.6, [ADR-0034/D23](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0034-work-orchestration.md)).**
  `akmon tool model_routing/route` (both CLIs) names a peer's standing card — `<dev root>/.local/route/cards/<peer>.md`,
  at most 40 lines — in the line it sends whenever that file holds text; a card past the bound, unreadable, or not a
  regular file refuses the send before anything is written. The line also asks for the developer's word, and `accept`
  refuses a ready report that names no `From the developer:` line outside a code fence; each instruction the report
  names is printed after the acceptance in the report's order, and `none` alone prints nothing.
  `route care <peer> [--next BRIEF] [--json]` reads the peer's harness record — the session of the project whose own
  tool call acknowledges the last delivered assignment — and advises between assignments: go on under the threshold
  (200,000 tokens or 60% of the window, whichever is less), compact past it (the head does it, and asks the developer
  first when they may have written there), clear for another ergon (the developer decides, each time), wait while an
  assignment is open; an unknown fill — no record, more than one, no reader — compacts nothing.
  `route compact <peer> [--confirmed]` and `route clear <peer> [--confirmed]` type the harness's own command
  (`/compact`, `/compress`, `/clear`) into the peer's session between assignments — never during an open assignment,
  never into a busy session, and only through the terminal wrapper; an unmeasured harness and a peer with no terminal
  get the command printed for the developer instead. `accept` keeps the terminal's turn count in
  `<dev root>/.local/route/care/<peer>.json`; `compact` asks for the developer's word when that count moved or is
  absent, or the fill is unknown, `clear` always asks, and both keep the count again when done; enrolling a peer
  again drops the file. After a clear `care` reads the fill unknown — cleared since the last assignment — and advises
  go on for every next brief. Check: send a brief
  to a peer with a card — the printed line carries the card's path and the ask; accept a report without the line —
  it is refused and the assignment stays reported; care for a peer with an open assignment — it waits; care with
  `--next` in another ergon — it clears.
- **`QWEN.md`, generated by `akmon sync` (A49):** Qwen Code cannot keep a context file from a
  subagent, so its sessions import the owner-dialogue rules as before.
- **Action requests are coded `G-` (A49):** a request to the owner for a decision keeps `D-`, and a
  request for an action — a go-ahead to write, commit, run — takes `G-` (`rules/collaboration.md`).
- **The `agent-tooling` archetype and the `agent-harness` domain profile:** for a project that builds
  what AI coding agents run with — one harness-neutral statement per behaviour, an adapter per harness
  through the carriers it has, carriers measured before they are relied on.
- **`stats-digest` reports what share of sessions needed code (A49).** The digest and the full report
  of `akmon tool model_routing/stats` gain a code-touch section: every main session and subagent
  transcript beside the located transcript is classified `code-edit` (an Edit, Write, MultiEdit or
  NotebookEdit on a code file), `code-read` (a Read of a code file or a Bash command running tests,
  linters or tools) or `no-code`, with counts and shares per group, the no-code share per subagent type
  and the median user turn of the first touch. What counts as code (extensions, tools, test-command
  patterns) is data in `tools/model_routing/stats.json`; a Bash write and Grep/Glob are not counted,
  which the output says. The skill carries the principle: measure the share of sessions that never touch
  what a rule governs before moving that rule from session start to on-demand loading.
- **Knowledge lookup: gather with the user what no source gives; industry practice before a math question (C206).**
  A new pipeline, `pipelines/knowledge-lookup.md`, linked from the common guardrail: knowledge comes
  from the project's records, then documentation, then the ordinary web request; what a bot check or a
  sign-in keeps from it is gathered with the user in the `akmon-browser` shared window (or pasted by
  the user), never around a site's bot check or terms of use, and recorded with its source. On the
  user's request the agent opens the project's Chrome; each project keeps its own. A math question
  to the owner first gathers the established approaches with their sources and the project's current
  one; each option says who does it that way, a departure from common practice says why, an approach
  with no source is named unconfirmed. The `akmon-browser` skill and the `quant` profile link it.
- **The work style: `delegating` or `controlling` (C203, [ADR-0031/D03](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0031-work-styles-delegating-and-controlling.md)).**
  The first valid of: the owner typing `/style delegating|controlling` (a new `work-style`
  `UserPromptSubmit` hook, wired by `akmon sync` for Claude and Codex, stores it per session in
  `<dev root>/.local/work-sessions.json`, the newest 50), `<dev root>/.local/work.json` (`{"style": ...}`),
  `[work] style` in `<dev root>/.akmon.toml`, then the default `delegating`. SessionStart context gains one
  line, `work style: <style> (<source>)`. Check: re-run `akmon sync` (the generated wiring gains the
  hook; the Codex `UserPromptSubmit` entry carries no matcher). Claude Code hands an unregistered `/style` to the hook in headless runs (M238); the interactive
  TUI and a live Codex run are unmeasured, and the file levels work regardless.
- **The access matrix by actor: what a `developer` or an `autonomous` run may do (C203, [ADR-0031/D07](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0031-work-styles-delegating-and-controlling.md)).**
  `common/access_matrix.json` gives, per actor and per action class, `allow`, `ask` or `deny`. The actor is
  read from `AKMON_ACTOR`; unset or unknown is `developer`, and `autonomous` is the other row. The commit
  guard reads it for `git push`, `git tag`, history and ref writes, and for `gh pr create`, `gh pr merge`
  and `gh release create`, and `glab mr create` and `glab mr merge`. `develop` is protected for an
  autonomous run like the default branch (a `protected_branches` list in the matrix: no history write on it,
  no push to it). A developer run keeps its `git` outcomes and now asks before `gh pr create|merge`,
  `gh release create` and `glab mr create|merge` — so a headless run without `AKMON_ACTOR` is denied them. A pull request or merge request is opened into the default
  branch or the forge's default base; any other base, `develop` included, asks a developer and is denied to
  an autonomous run (`--base`/`-B` for `gh`, `--target-branch`/`-b` for `glab`). An AI `Co-Authored-By` trailer is denied for
  every actor by a floor the matrix cannot soften — in `glab` commands too — and a matrix whose `ai_trailer` cell is not `deny`, or whose
  `protected_branches` is not a list per actor, is refused as a broken data file.
  Check: set `AKMON_ACTOR` in the environment that launches an autonomous run; a missing or broken row is
  an error, never a permission.
  An autonomous run's **own branch** is the one the launcher names in `AKMON_RUN_BRANCH` (exact); with no
  value, a branch under `agent/` whose next segment starts with a task id (`agent/C203-…`, `agent/_T3-…`),
  from a new `run_branch_patterns` list per actor in the matrix. A history write on another named branch of
  a checkout (a new action class, `history_not_run_branch`) and a push whose destination is not that branch
  are denied; a linked worktree's branch stays its own, and a developer run reads neither. `release/*` is
  protected like `develop` (a trailing `*` in `protected_branches` is a prefix). When the commit guard
  cannot read the matrix, or fails while evaluating a command, an autonomous run is **denied** (a developer
  run still fails open, [ADR 0013](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0013-hook-survivability-and-crash-posture.md)); the actor is read before the matrix, so the deny depends on neither.
  **An agent never writes the `env` of a harness settings file (every actor).** A new `settings-env-guard`
  hook denies an `Edit`, `Write` or `MultiEdit` that changes the parsed `env` of `.claude/settings.json` or
  `.claude/settings.local.json`, or any `env`/`shell_environment_policy` text of a Codex `.codex/config.toml`,
  and the `Bash` guard denies a command that writes one of them (redirection, `tee`, `sed -i`, `perl -i`,
  `cp`/`mv`/`install`, `dd of=`); an edit that leaves `env` identical, and a read, pass. Check: re-run
  `akmon sync` (the generated Claude wiring gains the hook; Codex is not wired for it, see `CAPABILITIES.md`).
- **`park write` prints a block commit in the controlling style (C203, [ADR-0031/D04](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0031-work-styles-delegating-and-controlling.md)).**
  In the controlling work style, run from the main checkout, `park write` prints a `Block commit` section:
  a `cd` into the repository root, `git add --` of the owned paths (or of the paths `git status` reports
  as changed), and `git commit -m` with the `--commit-message` text escaped for double quotes, or a
  `<message>` placeholder the agent proposes. The tool prints the section and runs nothing; the owner runs
  it or asks the agent to. Check: in the controlling style it prints the section from any directory of the
  checkout; the delegating style, the default, prints the ergon path only.
- **Agents are listed in the order of the delivery chain, and a learning run is offered before a
  pull request (C180,
  [ADR-0026](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0026-agents-of-the-delivery-chain.md)/D08).**
  `agents/agents.json` keys are the chain's order — development, learning, release — and the
  session-start roster, the `akmon init` AGENTS.md block and the docs follow it, a project's own
  agents after them by name; `akmon init` writes the learning charter before the release one. The
  roster leaves out a legacy role-named charter directory (`review/`, `architect/`, `engineer/`,
  `learn/`) once the agent that owns the role has a charter of its own. The `release` skill and
  `pipelines/code-flow.md` tell the owner a learning run is due before a pull request when
  `akmon learn status` counts a session since the last run, and offer the `learning` skill without
  starting it.
- **The learning agent's run record, reminder and skill (C177,
  [ADR-0026](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0026-agents-of-the-delivery-chain.md)/D07).**
  A new `learning-reminder` SessionStart hook records each session id once in
  `<AITNA_ROOT>/local/learning.json` (gitignored with the local layer) and, once at least one session
  has passed since the last learning run (the session just starting is not one) and 10 sessions or 7
  days have gone by, asks the model to tell the owner once to run the `learning` skill (and shows the
  owner the same line). A second-opinion run is neither counted nor reminded, an unattended
  (`claude -p`) run is counted but not reminded, and concurrent writes are serialised by a lock
  file beside the record. Change the
  thresholds with `[learning] reminder_sessions` and `reminder_days` in `<AITNA_ROOT>/.akmon.toml`.
  `akmon sync` wires the hook for Claude and as a Codex route (`codex-hook learning-reminder`), so a
  consumer that runs `akmon verify` on Codex will find one more hook to trust. `akmon learn status`,
  `sessions` and `mark` show the counts, list this project's Claude transcripts (also those started
  in a directory inside it) and Codex sessions since the last run (before the first run: since
  counting began; `--all` lists every one) under a listing-time line, and record the end of a run
  (`mark --at <that time>` keeps activity after the listing). `akmon verify` warns
  (`charters.role-link-target`) when a charter links a role or agent definition the standard tree
  lacks. The `akmon init` AGENTS.md block now names the
  development, release and learning charters (an existing block is not rewritten). Check: run
  `akmon sync` after bumping the pin so the new hook is wired.

- **`akmon trust` — a project's own grant files take effect only once the owner accepted their
  digest (C172, [ADR-0025/D04, D05](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0025-actors-and-action-repertoire.md)),
  as a trial.** `status`, `diff`, `accept`, `revoke` and `report` work on every file under
  `<AITNA_ROOT>/grants/` (provisional name) or on the paths given. A digest is the SHA-256 of the
  content, not bound to a project or a path; the store is `$AKMON_TRUST_DIR`, else
  `$XDG_STATE_HOME/akmon/trust`, else `~/.local/state/akmon/trust`, outside every checkout.
  `accept` shows the change since the last accepted version of the same path and asks at the
  terminal; it is refused when stdin is not a terminal and has no `--yes`. The store may not lie
  inside the project's checkout (a store path, symbolic links followed, inside the project root is
  refused), and the history is kept per project and path: a file new to a project is `new`, shown as
  a diff against another project's accepted version under that project's name. The interactive-terminal
  check is not a security boundary (a pseudo-terminal passes it, and a process running as the same
  user can write the store); containment until C173 is the launcher giving an autonomous run the store
  read-only. Nothing reads the store yet: the hook that enforces it is C173.
- **Second opinion from any harness and model; the priorities are followed or proposed
  ([ADR-0024/D15](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  `qwen`, `opencode` and `pi` join `claude` and `codex` as carriers; the last three ship with an
  **unmeasured** invocation. The session is stated with `--session-provider` / `--session-model`
  (recorded as `session` by `init`); `second_opinion` takes `--list` (propose the ranked chain
  and the skip ledger, run nothing), `--rank N` and `--provider carrier[:model]`. A carrier that
  fronts several families declares `model_families` in an overlay row; an undeclared family is
  skipped and named, never counted as diverse.
- **A developer-local routing overlay, `<aitna>/local/model-routing.json`
  ([ADR-0024/D11](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  The gitignored `local/` folder may hold a hand-owned overlay of the same shape as
  `<aitna>/model-routing.json`; it merges last, so it is the strongest layer (a `ladder` there
  replaces the project's whole), and an unknown-prior ask names it first. A declared `argv`
  that is unpinned now drops a bare flag together with its lone `{model}` element
  (`["qwen", "-m", "{model}"]` runs as `["qwen"]`). An overlay that is not a JSON object is
  refused with an error naming the file.

- **`init --session-family` and a closed, extendable family vocabulary
  ([ADR-0024/D01, D15](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  `model_routing/init --session-family F` records the priors a session answers with in the `session`
  stanza (kept only while its model is unchanged). `F` must be a key of the new registry object
  `second_opinion_policy.families` (`claude`, `gpt`, `qwen`, `gemini`); an overlay adds a family by
  key (`"families": {"deepseek": "…"}`), not by restating the list. Tier binding stays with a vendor
  block, so `--vendor qwen` (a carrier) is still refused, now with a message naming
  `--session-provider` as the way to start from that harness.
- **`akmon verify` checks the registry the project overlay produces.** Every
  `second_opinion_policy.ladder` id must exist in the merged `providers` table, and each
  overlay-declared row must carry a `family` key from the vocabulary (its `model_families` values
  too), an `argv` that is a non-empty list with `{model}` where a pin is declared or ladder-pinned,
  a known `prompt` and `repo`, or the id of a shipped carrier; each finding quotes the overlay file.
  The developer-local overlay is not read. An unknown ladder id at run time now names the
  developer-local and project overlay files to edit.
- **Model aliases resolve to concrete ids, and `model_routing/models` refreshes them on request
  ([ADR-0024/D16](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  `akmon tool model_routing/models` lists the resolved aliases stored in `<aitna>/local/model-aliases.json`
  and what a refresh would write; `--refresh [--provider P] [--dry-run]` writes that file from the provider
  row's declared catalog (`codex-models-cache` is the one supported format). It is the only place akmon
  reads a carrier's catalog, and it runs only when invoked. The second-opinion runner resolves an alias
  pin through that file; `--list`, `--dry-run` and the report header show the concrete model
  (`sol→gpt-6.1-sol`). Provider rows gain `aliases: true` and `catalog`, both checked by `akmon verify`.
  The file is generated and gitignored with the local layer; it is never hand-owned.
- **The second opinion can run on a carrier's own model
  ([ADR-0024/D16](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  The reserved token `default` (`codex:default` in a ladder entry or in `--provider`) and the runner flag
  `--default-model` drop the model pin: the carrier uses the model it is configured with, no alias is
  resolved and no refresh is needed. The header shows `model=(default)`; `--list` marks such a candidate
  `pin=default`. `akmon verify` refuses a provider whose `models` lists `default`.
- **A reasoning effort rides on the model: `carrier:model@effort`
  ([ADR-0024/D17](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  A ladder entry, a `models` entry or `--provider` may end in `@level`; a provider row says how the level
  is sent with `efforts` (`flag` holding `{effort}`, `levels` weakest first), and the header and `--list`
  show `model=opus@high`. A carrier with no `efforts`, or a level outside `levels`, is refused with one
  line (exit 2); akmon never forwards a level the row does not list. The shipped `claude`, `codex` and
  `pi` rows carry the levels measured in M188; `opencode` and `qwen` carry none. `akmon verify` checks an
  `efforts` row and the `@level` of a `models` entry.

- **The release and learning agents have a shipped definition and a charter of their own (C176,
  [ADR-0026/D06](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0026-agents-of-the-delivery-chain.md)).**
  akmon ships `agents/`: `development.md`, `release.md`, `learning.md`, an `agents/README.md` that
  says what an agent definition, a role and a charter each are, and `agents/agents.json`, the one
  table of which roles each agent works in. `akmon init` now also writes
  `<AITNA_ROOT>/agents/release/README.md` and `<AITNA_ROOT>/agents/learning/README.md` beside the
  development charter, each linking its definition and carrying a section for the agent's one role
  (`release`, `learn`); a file already there stays untouched. A charter directory named `learn/` is
  now a legacy layout: `akmon verify` passes it with a `charters.legacy-role-dir` warning that names
  `learning/` as the successor, and `verify --strict` still passes, like the other role-named
  directories. `charters.role-link` accepts a link to `akmon/agents/` as well as `akmon/roles/`. The
  session-start roster names the three agents with their roles from `agents/agents.json`
  (`development — roles review, architect, engineer; learning — role learn; release — role
  release`); a charter that names no shipped agent keeps reading its roles from the `roles/` links
  it holds, else its own name. Check: if you keep a `<AITNA_ROOT>/agents/learn/` charter, move its
  content to `agents/learning/README.md` and delete the directory; add the new `release/` and
  `learning/` charters by re-running `akmon init`.
- **`akmon learn digest` — the cost counts of recorded sessions as measurement rows (A91.2).** It reads the
  same sessions as `akmon learn sessions` (Claude Code transcripts and Codex sessions; `--all` for every one)
  and prints, without writing, rows of compactions, interrupts, owner messages, test runs, stash and revert
  commands, and delegate calls with their models, time, tokens, starting context and cost. Cost is priced at
  the vendor's list prices kept as data in `common/session_digest.json`: a cache write is priced by its tier
  (5 minutes or 1 hour, as the transcript records it), and a model with a long-prompt tier is priced per
  request by its prompt's size.
- **`akmon tool task check|ready` — a task read from its tracker and its description checked
  ([ADR-0036](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0036-the-task-model.md)).**
  A task is named `<resource>:<key>` (`local:A94`, `github:134`); `local` reads the backlog file, and a
  project declares any other tracker in `<AITNA_ROOT>/.akmon.toml` as `[trackers.<resource>]` with `kind`,
  `url` and `token_env`, the environment variable that holds the credential. GitHub is the one kind shipped,
  read over REST; another is registered by naming its module, `adapter = "pkg.module"`. A tracker with no
  state of its own for `blocked` or `deferred` marks it with a label, `blocked_label` and `deferred_label`,
  by default `blocked` and `deferred`; an issue with both is `blocked`. `check` lists what the task's
  description lacks against its contract; `ready` says whether the task can start. Check: nothing to do
  until you declare a tracker; then export its token variable.
- **The Rust language profile, `profiles/rust.md`, with `profiles/rust-lints.toml`.** `akmon init` and
  `akmon sync` import it from `AGENTS.md` for a project with a `Cargo.toml` or a declared `rust` language;
  Cargo cannot extend a file, so a project copies the lint tables (rustc and clippy, each annotated) into
  its `Cargo.toml`, or `[workspace.lints]` of a workspace root, and adjusts them there. The
  always-loaded caps grew to hold the largest language profile: 752 lines and 46,900 bytes for a consumer.
  Check: a Rust project re-runs `akmon sync`; a project that pins the always-loaded caps in its own checks
  raises them.
- **`second_opinion --question` sends a question to the reader without the author's choice (A97).**
  `akmon tool model_routing/second_opinion --question <file>` takes the place of `--gate-pack`: the
  question file — Markdown `## Question` / `## Options` (`- (letter) text`, two or more) / optional
  `## Context`, the format of `tools/model_routing/blind_question.py` — is read, masked like a gate
  pack and parsed; a file whose lines show the recommendation is refused (one line, exit 2, nothing
  started). The reader gets the built prompt as it is — independent, judging the question on its
  merits, answering with `ANSWER: (<letter>)` or `ANSWER: none` and `QUOTE: …` — and the tool reads
  the answer back against the masked question, printing and filing it right after the result line:
  `answer: (b)` with `quote: …`, `answer: none`, or `answer: unusable: <message>` (exit 1; the report
  is written in all three cases). `--gate` may be left out and is then `question`; both CLIs. Check:
  `akmon tool model_routing/second_opinion --question <file> --dry-run`.

### Changed
- **Several jobs of one task gather on an integration branch, and the agent removes a carried worktree it made
  (A83, [ADR-0029/D14](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0029-ergon-athlos-step-one-method-of-work.md)).**
  Each reviewed job enters `_aitna/<id>-wave.<n>` as one commit; the owner takes it whole into the task's work branch
  with `git merge --ff-only`. A single job is still carried by a squash. Guardrail § Commits & ownership and
  `code-flow`, Carry. Nothing to do on upgrade.
- **`park hold` refuses a tree that is not free, `route send --writes` accepts any tree the sender holds, and a brief
  names no path outside the project (C257, [ADR-0029/D13](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0029-ergon-athlos-step-one-method-of-work.md)).**
  `park hold <id> --number <n>` is refused when another live lease names the same tree, and in a main checkout with
  uncommitted changes that nobody claims; the refusal names the holder or the paths, and the worktree to make.
  `route send --writes` asked for a job worktree; it now takes the main checkout too, and refuses a tree the sender
  holds no lease of. It needs a named sender: `--session-provider` and `--session-id`, or the harness's own
  variables. `park/brief check-brief`, `task check --mode brief` and so `route send` refuse a Scope that names a path
  outside the project and its worktrees (`~/…`, `/tmp/…`, a folder beside the project). Check: move such a path to
  `.tmp/<task>/` of the tree, or to Out of scope when it is only mentioned; take the lease before a send that writes.
  The guardrail and the rules of the head and of a delegate state the same.
- **Short rules from akmon's own practice.** The owner's session shows the whole text it asks to accept, and
  puts a linked design as one proposal (`rules/collaboration.md`); a delegate ends its background work before it
  reports, and reports a refused command instead of rebuilding it (`rules/unattended.md`); a review finding
  states its basis (`roles/review.md`). Check: run `akmon sync` and commit the refreshed copies.
- **A final release requires an empty `## Unreleased` (C138).** `release_check --check` (both the
  Python tool and its JS twin) now reports `error release.changelog-window` when the version is final
  and any `## Unreleased` section still holds an entry line; empty `### Added`-style subheadings are
  not entries. Check: before tagging a final version, move the entries under its `## vX.Y.Z` heading.
- **The session-start context is trimmed and de-duplicated, and the code rules have their own file (A49).**
  Consumer-visible: `rules/code.md` — reuse, code design, API shape and don't-duplicate, moved verbatim
  out of `guardrails/_common.md` — is the fourth file of the managed imports region, so `akmon sync`
  adds one `@.../rules/code.md` line and materializes the file in package mode; the shipped
  `profiles/python.md` and `profiles/js.md` now say "the code rules" where they said "the common
  guardrail's § Code design". Every `Runtime check:` paragraph of the guardrail is one line pointing at
  `hooks/README.md`; the delegation rule in the generated AGENTS block, the session-start hook line and the
  model-routing line is said once each, the work-style clause intact; the generated `CLAUDE.md` no longer
  claims AGENTS.md carries a "read memory at session start" rule. No rule was dropped. Check: run
  `akmon sync` and commit the new import line and the refreshed `CLAUDE.md`. The always-loaded count
  (`caps.always-loaded`, in `akmon verify` and akmon's own CI) now also counts the session-start hook
  text as a ceiling, reported as `hooks=<bytes>` in the finding, so moving a rule into a hook is not a
  false saving; the consumer cap rises by that share, with nothing to do on your side.
  akmon's own gates are declared in its record (`meta/.akmon.toml`: `[test].runner`, `[check]`), so
  `akmon check` runs them and `akmon verify` no longer asks the standard running itself for the attach
  keys; nothing changes for a consumer. `pipelines/pre-commit.md` now says the concrete commands come
  from the project record's `[test].runner` and `[check]` (`<dev root>/.akmon.toml`), and from the
  project's `AGENTS.md` only where the record names none.
  akmon's own self-CI now takes its change set from git and defers its two slowest legs to the full run
  and CI, an akmon-only change; the one shipped file touched is `BOOTSTRAP.md`, whose example delegation
  bullet now matches what `akmon init` writes, work-style clause included.
- **The dev-layer root is declared by a `.aitna-root` file, and the `AITNA_ROOT` environment
  variable is removed (C157,
  [ADR-0022](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0022-local-layer-index-and-plans.md)/D09).**
  Consumer-visible: `AITNA_ROOT` is no longer read by any tool or hook, in either implementation;
  `akmon verify` warns `environment.aitna-root-ignored` while it is still set (and `--strict` fails
  on it). A project whose dev layer is not `_aitna/` states it in `.aitna-root` at the project root,
  one line holding a project-root-relative path (`tools/ai`); an absent file means `_aitna`, and an
  absolute path, one climbing with `..` or one resolving outside the project is refused. Check: if
  you exported `AITNA_ROOT`, run `akmon update --aitna-root <path>` (or `akmon init --aitna-root
  <path>`), which writes the file, commit it, then unset the variable in shells and CI. `akmon init`
  writes the file only for a non-default root and no longer prints the `export AITNA_ROOT=` step; a
  run that is declined at the prompt or refused before it applies anything leaves `.aitna-root` as it
  found it. A directory holding `AGENTS.md` and `.aitna-root` is a project root. With no project
  root found the
  local-layer writers (the learning record and `akmon learn mark`, the routing alias refresh, gate
  packs and coverage maps without `--out`, `akmon trust accept` and `revoke`) print the notice and
  write nothing, and the learning-reminder and model-routing hooks stay silent. `akmon learn`
  accepts `--project-root`. Messages that wrote `<AITNA_ROOT>` now write `<dev root>`.
- **The role declaration is `🧭 role: <name> — <focus>`, and a charter is one directory per agent
  (A72, [ADR-0027/D03, D04](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0027-names-of-agents-actors-roles-and-delegates.md)).**
  Both carry a one-release tolerance. *Declaration:* the hooks' guidance, the `AGENTS.md` block
  `akmon init` writes and the `guardrails/_common.md` rule now say `role:`; `🧭 agent:` is still read
  as an alias (the active-role reader behind the delegation advisory and the gate audit accepts
  both), so a session or a project note that still writes it keeps working. *Charter:* `akmon init`
  writes `<AITNA_ROOT>/agents/development/README.md` — one charter for the development agent, with a
  section per role (`review`, `architect`, `engineer`) — in place of one directory per role, and the
  `AGENTS.md` block it writes links that charter. A role-named directory
  (`<AITNA_ROOT>/agents/architect/`, `engineer/`, `review/`) still passes `akmon verify`, with a
  `charters.legacy-role-dir` warning that is shown but never fails `verify --strict` (the CI step
  `akmon init` ships runs it, so a pin bump does not turn an existing consumer red; the exemption is
  removed with the tolerance; `release/` is an agent, not a role of the development agent, and carries
  none, while `learn/` joins the legacy directories, see the agent-definitions entry under Added). The
  session-start roster now reads each agent with its roles (`development —
  roles review, architect, engineer`; `release — role release`), so a model declares a role, never an
  agent name. Check: move each role directory's content into the matching
  section of `agents/development/README.md`, delete the directory, and update the
  `AGENTS.md` block's agent line to link the new charter; replace `🧭 agent:` with `🧭 role:` in
  your own notes and prompts. The alias and the legacy-directory warning are removed in the release
  after this one.
- **`roles/release.md` and `roles/learn.md` moved into the agent definitions (C176,
  [ADR-0026/D06](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0026-agents-of-the-delivery-chain.md)).**
  `roles/` keeps the three roles of the development agent; the release agent is defined in
  `agents/release.md` and the learning agent in `agents/learning.md`, each working in one mode that
  keeps its name (`release`, `learn`), so `🧭 role: release` and `🧭 role: learn` stay valid. The
  standard-tree layout check requires `agents/README.md`, `agents.json`, `development.md`,
  `learning.md` and `release.md` instead of the two role files, and the wheel, the npm package and a
  vendored mount carry `agents/`. The release agent's boundary text is unchanged in effect: the
  owner still runs the landing commands until the repertoire of C173 enforces ADR 0026/D04.
  Check: a link or note of yours to `roles/release.md` or `roles/learn.md` now reads
  `agents/release.md` or `agents/learning.md`; `release_check --subject package` still reads
  `<AITNA_ROOT>/agents/release/README.md` as an optional note.
- **The shipped codex `sol` pin is resolved, not sent raw
  ([ADR-0024/D16](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  A ChatGPT-account codex rejects the alias `sol` (HTTP 400 `model_not_found`). The runner now sends the
  concrete id from the local file, and an alias with no mapping is refused: exit 2, one line naming the
  refresh command, and nothing is sent to the carrier. A concrete id passed as `--provider codex:<id>`
  still runs unchanged. Check: on a codex consumer, run `akmon tool model_routing/models --refresh --provider codex`
  once, and again when the carrier's catalog moves; `--list` then shows `sol→<concrete id>` instead of
  `sol→(unresolved)`.
- **Owner decision requests have stable mnemonic codes (A44).** Requests such as
  **D-ORDER** and **D-SLICE** can be answered by code in any order or subset; unanswered
  items stay open. The common guardrail links the convention in design-flow. Ordinary
  unambiguous acceptance still works without a code; accepted ADR block IDs keep their role.
- **Model routing binds a committed harness ladder when no `--available` list is given (C147,
  [ADR-0004/D04](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0004-model-routing-capability-tiers.md#d04--committed-harness-ladder-and-opt-in-auditor-rung)).**
  The registry now carries `harness_rungs` and `auditor_only_rungs` per vendor, so the generated
  `.claude/agents/k_*.md` pin a concrete `model:` and no delegate silently inherits the
  orchestrator's model; the rung above the ladder is the auditor only on `init --auditor <alias>`,
  recorded in the local configuration as `auditor_opt_in`. The recorded `available` is the
  resolved ladder. Check: re-run `model_routing/init` (the registry hash changed, so the hook
  asks for it) and confirm the agent files carry `model:` lines.
- **`model_routing/init` refuses an inverted `--available` list.** The aliases the list shares
  with the committed ladder must keep its weakest-to-strongest order; one error line, exit 2,
  nothing written. An auditor-only alias in the list is dropped from the ladder it binds.
- **`akmon verify` checks the committed ladder's shape** (`routing.ladder`): `harness_rungs` a
  non-empty list of unique non-empty strings, `auditor_only_rungs` a list disjoint from it. A
  project overlay that sets neither is unaffected.

### Fixed
- **The second opinion's carrier no longer receives your whole environment or unmasked secrets (C248).** It gets the
  common variables and those its provider row names (`opinion_env`, `env_names`, `env_prefixes` in
  `tools/model_routing/registry.json`); secrets and e-mail addresses in the gate pack are masked before it is
  sent, and the run states both counts. Check: a carrier whose own configuration reads a key from a variable
  of another name now fails to sign in; allow it with
  `{"providers": {"<name>": {"env_names": {"<VARIABLE>": true}}}}` in the model-routing overlay. The changed
  registry makes the session start ask once for `akmon tool model_routing/init`.
- **`akmon verify` reports a CI job that cannot install akmon (C242).** When `pyproject.toml` takes akmon
  from a path outside the repository (`[tool.uv.sources]`, or a poetry path dependency) and a workflow
  runs the akmon checks, `ci.akmon-checks` is now a warning naming the workflow and the path, where it
  used to be OK; under `--strict` it fails. A workflow that passes `--no-sources` or
  `--no-sources-package`, sets `UV_NO_SOURCES`, or fetches `ai_akmon` itself is accepted.
- **Package-mode skill stubs no longer carry the virtualenv's Python version (C242).** For akmon installed
  into the project's own `.venv`, `akmon sync` wrote `.venv/lib/python3.14/site-packages/…` into the
  stubs, so `sync --check` failed on a machine or a CI runner with another Python, or with an editable
  install. The stub now names `$(akmon path)/skills/<name>/SKILL.md` for every installed akmon.
  Check: run `akmon sync` and commit the rewritten stubs.
- **Model routing works in a linked worktree (C243).** `.claude/model-routing.local.json` is ignored by git,
  so a session in a worktree of an initialized project was told that routing needs initialization and lost
  its binding and opt-ins. The hooks, `dispatch`, `init` and `second_opinion` now read the main
  checkout's file there, until the worktree has its own.
- **`sync` no longer reports every skill as a duplicate when two search roots are the same folder (C207).**
  Running akmon on itself, the standard tree is the project root, so `skills/` was read twice and
  each skill was flagged `duplicate skill name`; a folder reached through two roots is now read
  once, and two different folders holding one name stay an error.
- **`sync` on akmon's own repository writes the in-tree hook paths, in both implementations (C207).** With
  no mount at `<dev root>/akmon` and the project root being the running tree, `sync` names `hooks/`
  in place instead of the consumer mount `meta/akmon/hooks/`, imports the standard's files in place
  (`@guardrails/…`), and recognises its in-tree entries (`akmon_in_tree_hook_markers` in
  `bin/sync.json`) so a run replaces them rather than appending a dead duplicate set; `sync --check`
  passes on the committed `.claude/settings.json` and `.codex/hooks.json`. The self-hosted wiring is
  always the Python reference, so the JavaScript `sync` also writes `python3 …/hooks/*.py` there and no
  longer refuses akmon's tree for lacking a record; both read the Python command templates
  (`python_hook_command`, `python_codex_hook_command`) from `bin/sync.json`. A consumer is never
  self-hosted and its wiring is unchanged. `is_self_hosted` / `isSelfHosted`.
- **A hook `ask` reaches an owner who is present ([ADR-0025](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0025-actors-and-action-repertoire.md)/D06, C178).**
  The commit guard's `push`/`tag`/`merge` and commit-on-the-default-branch ask, and the delegation
  tier-floor ask, were turned into a deny whenever `permission_mode` was not `default`, so an
  attended session in `auto` could never answer them. A hook entry point now reads the host's
  `CLAUDE_CODE_SESSION_ATTENDED` (`1` attended, `0` unattended): an attended run keeps the ask, an
  unattended run (`-p`) gets the deny, and where the variable is absent (Codex, an older Claude
  Code) the earlier rule stands. `bypassPermissions` and `dontAsk` are never attended. The deny's
  suffix now names the permission mode and the attendance value. Nothing to change in a consumer;
  `akmon sync` carries the hooks.
- `~/.claude/projects/` directory names are derived the way Claude Code derives them: every
  character outside `[A-Za-z0-9]` becomes `-` (a project under `_name` or `my.app` was missed by
  `stats` before).

- **A declared provider row with no `report_dir` no longer crashes the runner
  ([ADR-0024/D12](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  `second_opinion` files its report under `.<provider id>/second-opinion/` (it died with
  `KeyError: 'report_dir'`).
- **A bad hand-owned routing overlay no longer takes a hook down
  ([ADR-0024/D05](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0024-second-opinion-by-model-priors.md)).**
  When `<aitna>/model-routing.json` is not a JSON object, the `model-routing`, `gate-audit` and
  `delegation-log` hooks print one stderr line naming the file instead of a bare crash notice; at
  `SessionStart` the owner also gets that line on both channels, and the gate audit and the role
  advisories are skipped until it is repaired.
- **`second_opinion.py --list` shows what a run would do.** A session of unknown priors now lists the
  disclosed last resort a run takes (or why none exists); it was hidden.
- **A carrier fed its prompt as an argument no longer waits on an inherited stdin.** Its stdin is the
  null device, so a harness that reads it to EOF (`opencode run`) ends instead of hanging.

## v0.4.0

### Breaking
- **Python 3.12 is the floor (C122).** The package and every shipped venv-free entry point,
  including the bare `python3` of generated hooks, require Python 3.12 or newer; 3.11 is no
  longer supported. Check: `python3 --version` on the hook host and the interpreter that
  installs akmon report 3.12 or newer; then rerun `akmon sync`.
- **Decision acceptance moves from the D2 ledger to thematic ADR blocks (C94 / ADR 0016).**
  Akmon no longer ships the D2 reminder hook, session counter, `tools/d2_ledger` CLI, or the
  `Pending → Approved → Verified` / manual commit-SHA workflow. Accepted choices use stable
  `Decision-ID: ADR-NNNN/DNN` blocks; implementation and evidence remain in tasks and reviews.
  The old `meta/D2_LEDGER.md` path is a compatibility tombstone and the frozen table lives under
  `meta/archive/`. Consumer migration is deliberately outside C94; remove `[d2_ledger]`
  configuration and old commands when a consumer next realigns.
- **The delegation-nudge environment overrides drop the old `KEYSTONE_` prefix (ADR 0008).**
  `KEYSTONE_DELEGATION_GRACE`, `KEYSTONE_DELEGATION_NUDGE_THRESHOLD` and
  `KEYSTONE_DELEGATION_ASK_THRESHOLD` are now `AKMON_DELEGATION_GRACE`,
  `AKMON_DELEGATION_NUDGE_THRESHOLD` and `AKMON_DELEGATION_ASK_THRESHOLD`; the old names are no
  longer read. A project or shell that sets one renames it, or the hook falls back to its
  defaults (grace 8, advisory 30, ask 120).

### Added
- **A guardrail rule that a hook checks at runtime now names that check, and akmon verifies the
  join (C53; ADR 0012 F7/F8, D07).** `guardrails/_common.md` replaces its three
  `> **Enforced** (not just documented) by …` blocks with `Runtime check: <policy-id> — <subset>`
  markers, adds the missing marker for the tier floor, and gains a `## Role declaration` section —
  the role rule was previously asserted only by a hook message and owned by no prose. Each marker
  states the **subset** the hook actually covers, so a rule that is only partly machine-checked no
  longer reads as covered whole: the commit marker says in as many words that "tests pass before a
  commit is offered" is not machine-checked. A self-check now fails when the two sides disagree —
  a marker with no callable, a callable with no marker, an unclassified public result, or a legacy
  bare claim — so the prose cannot quietly outlive the hook it names. Consumers see the new text
  after `akmon sync` and a fresh session; nothing to configure and no command changed.
- **`akmon update` moves a project to another akmon release and realigns it (A23/C92; ADR 0018 D03).**
  Without `--ref` it takes the newest release tag of the akmon repository and never moves the pin
  backwards; `--ref <tag>` picks one, and an older tag is a rollback it announces. It moves the pin
  the way the mount mode keeps it — a submodule checkout left unstaged, `uv add` into the pin's
  dependency group in mode `package` (uv only; other managers get the command printed), the target
  release's own `init` through `uvx` in mode `vendored` — then runs `akmon init`, `sync --check` and
  `verify --strict`. It never commits; mode `subtree` gets the `git subtree pull` printed. `init`'s
  "latest release" no longer counts a pre-release tag.
- **Google's Python rules as a standard ruff configuration, and `akmon check` over the project's
  own checks (C89; ADR 0014 D01).** Each rule now sits in the layer that can hold it
  ([ADR 0014](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0014-code-rules-catalog-and-language-profiles.md)): a principle for
  any language is in `guardrails/_common.md` § Code design; a rule a linter can check is in
  `profiles/ruff.toml`, akmon's Python rules as a plain ruff configuration annotated with Google
  Python Style Guide sections, which runs with or without akmon (`ruff check --config …`, or
  `extend` from the project's own ruff configuration); the rest is in the Python language profile
  `profiles/python.md` and the environment profile `profiles/python-stdlib.md`. `akmon check`
  (mounted: `python3 _aitna/akmon/bin/check.py`) runs the checks a project declares under
  `[check]` in `<AITNA_ROOT>/.akmon.toml` — its own linter and type checker, or ruff with akmon's
  rules — passing their output through and exiting 1 when one fails; the pre-commit pipeline runs
  `akmon check --changed`, and `akmon verify` reports a malformed entry (`check.config`).
  `akmon init` sets `[check]` up once: the project's own ruff, flake8, pylint or mypy when it has
  them; otherwise — offered, `--checks own|akmon|none` to decide — ruff with akmon's rules through
  a standard `extend`. Package mode materializes an extended rules file at
  `<AITNA_ROOT>/.akmon/profiles/ruff.toml`. `sync` now checks a mounted consumer's `@`-imports
  and ruff `extend` as well: a target the mount cannot resolve is a plan error.
- **`akmon verify` checks live Codex hook delivery (C70; ADR 0012 D03).** Generated wiring only proves
  the hooks *file* is correct; a live probe (N7) measured that a discovered `SessionStart`/
  `PreToolUse` entry can still be reported `enabled: true` while its persisted trust is absent
  (`untrusted`) or stale (`modified`), and the handler simply never fires. `verify` now asks the
  authoritative `codex app-server` `hooks/list` route about the wiring in `.codex/hooks.json`,
  once, after generated wiring itself validates. Missing, disabled, `untrusted`, or `modified`
  expected entries collapse into one `warn codex.host-trust` finding (`--strict` fails); an
  absent Codex installation is a neutral `ok` skip, never a delivery claim; a resolved
  installation whose `hooks/list` answer cannot be trusted (timeout, closed pipe, malformed or
  error response) is the same warn rather than an inferred delivery claim either way. The check
  parses no host config, computes no hash, and grants no trust — remediation is named through
  `/hooks` only.
- **`akmon hook <name> [args...]` (C77):** runs one hook out of the resolved standard tree — the
  mount when there is one, the installed package otherwise. It exists so the generated vendor
  wiring can name a hook **without a path**, which is what a package-mode consumer needs and what
  let the copied hook tree go (see Changed). Called by generated wiring, not by hand: the argv
  tail passes through verbatim (`akmon hook codex-hook role-on-code`), and a path where a name
  belongs is refused.
- **`akmon init` (C37):** one command attaches the standard to a project in any of the four
  mount modes — `submodule` (default when the project is a git repo that can reach the akmon
  repository, pinned at the latest release tag unless `--ref` says otherwise), `vendored`
  (an offline copy of the same tree the wheel ships), `subtree`, and `package` (no tree in the
  repo; the pin lives in the consumer's dev group). It creates the `<AITNA_ROOT>/` layout
  (`agents/{review,architect,engineer}`, `skills/`, `tools/`, `memory/` + index, `TASKS.md`
  seeded in the typed one-line entry grammar), writes the `AGENTS.md` akmon block and the
  `.akmon.toml` integration record, adds the `.gitignore` entries, writes a CI workflow when
  the project has none, then runs `sync` and the model-routing initializer. Judgement steps
  stay with the owner and are printed as next steps: the archetype/guardrail classification and
  the `[test].runner` pin.
  - **Commits stay the owner's (D5).** `init` creates no commit. The only index write is git's
    own: `git submodule add` stages `.gitmodules` and the gitlink, and `init` corrects *that*
    entry to the ref it checked out instead of the commit git happened to clone — on the run
    that creates the submodule and only there. Moving an **existing** pin with `--ref` is a
    bump: the worktree moves, the index is left alone, and staging it is printed as a step.
    Mode `subtree` is *refused* while the subtree is absent — `git subtree add` writes a squash
    commit and a merge commit — and prints the command to run, plus the
    `akmon init --mode subtree --ref <ref>` to run after it. Retiring a mount is a deletion of
    tracked files, so switching between two mounted modes is refused while the old mount is
    still on disk, with the removal commands printed for the owner to run.
  - **A re-run realigns, and refuses what a realign is not.** Existing project text is never
    rewritten (akmon block, backlog, memory index, charters); `.akmon.toml` keys are upserted
    one at a time; an existing submodule pin is not bumped (`--ref` moves it). Which mount a
    project has is answered by **git**, not by the files at the path — a vendored copy and a
    subtree carry the same `bin/sync.py` a submodule does — and a directory is adopted as an
    akmon tree only when it carries several of the standard's markers, never one. Changing the
    *mount mode* is a migration, not a realign, and needs `--switch-mode`, after which the
    edits `init` must not make — re-pointing the akmon block, removing the dead mount, updating
    the CI commands — are printed as steps. Mode `vendored` **replaces** each tree member
    rather than merging into it, so files a later akmon version dropped do not survive forever,
    and it refuses to copy over a directory that is not an akmon tree.
  - **Pins are honest per mode.** `--ref` pins submodule and subtree mounts and selects the
    manifest line printed for package mode; without it package mode queries the requested
    repository and uses its highest existing release tag, never a tag synthesized from the
    installed version. If that tag cannot be proved, `init` asks for an explicit `--ref`.
    `vendored` refuses `--ref` outright, because its pin *is* the installed package's version.
    In package mode the manifest is scanned for the akmon requirement and its dependency class
    (`bin/sync.py::package_pin_status`, shared with `verify` so the two cannot disagree): every
    declaration is read and the worst answer wins; distribution-name matching is case-insensitive;
    a `[tool.uv.sources]` entry is a source override rather than a declaration; and an `akmon` key
    in an unrelated tool table or a bare mention in prose is not a pin. Mode `package` mounts no
    tree, so that declaration *is* the
    mount: `init` **exits 1** while it is missing or sits in runtime dependencies/an extra,
    rather than reporting success over a project where no `akmon` command can resolve
    (ADR 0009 §4).
  - **The dev-layer root must stay inside the project.** `AITNA_ROOT` is a project-root-relative
    path by contract; an absolute path or one climbing out with `..` is refused — whether it
    arrives as `--aitna-root` or from the environment — instead of scattering the dev layer,
    the integration record and the mount outside the project.
  - New flags: `--mode`, `--aitna-root`, `--project-root`, `--repo`, `--ref`, `--archetype`,
    `--language`, `--no-ci`, `--switch-mode`, `--yes`.
- **Codex runtime contract (C39):** self-hosted `AGENTS.md` for akmon itself, a direct
  delegation-default clause in the consumer template, SessionStart defense in depth, and
  verifier coverage that rejects an import-only delegation contract.

- **`verify`: the package-mode pin is now a contract check.** In mount mode `package` with a
  `pyproject.toml` present, `verify` errors on a akmon pin declared as a runtime dependency or
  an extra (dev tooling must not reach the consumer's own users) and warns — so `--strict`
  fails — when there is no dev-group pin at all. Projects with no Python manifest are not
  checked; non-Python consumers stay a design open point.
- **`CAPABILITIES.md` — the vendor capability matrix, six axes per claim (C57).** A new top-level
  document, shipped and mounted beside `MODEL.md`, replaces the glyph grid that used to live in
  `README.md`. Each claim — one capability on one harness — answers six questions separately:
  `documented`, `delivered`, the complete `vendor / version / event / matcher` route, the
  boundary `effect`, the `crash-posture`, and the `evidence` behind whatever it measured. An
  `ask`/`deny` effect over an unmeasured route coordinate is now an error, and any enforcement
  claim standing beside a vendor or harness event *outside* the marked region is rejected as a
  second authority. The conversion demoted claims that were never measured: the Gemini pointer
  now reads `delivered: unmeasured` rather than a bare check-mark, and two Claude enforcement
  rows carry a warning until C52 measures their crash posture — an exemption named for those two
  rows only; any other enforcement claim without a crash measurement is an error. **The second-opinion rows on both
  harnesses also read `delivered: unmeasured`:** akmon builds the argv and its tests pin it, but
  they run only `--dry-run`, so nothing has yet observed the command reaching a harness. A
  dry-run says what akmon emits, not what the harness accepts (probe tracked as N8).
- **A declared runtime contract (C57).** `common/runtime.py` states what akmon needs on a host —
  POSIX shell and `python3` always, `git` on the Codex route because the generated Codex wiring
  resolves the project root through `$(git rev-parse --show-toplevel)`, `claude` and `codex`
  optional — and Windows is declared unsupported rather than merely untested. The declaration is
  checked against what akmon actually emits, so wiring that stops needing a binary makes the
  declaration fail instead of outliving it. The check tokenizes a generated command as a shell
  would, so a binary behind a `&&`, `;` or `|` cannot stay undeclared, an operator inside a
  quoted argument is not mistaken for one, and a wrapper such as `nice` counts as a requirement
  alongside the command it runs. Command substitutions are read the same way — quoting decides
  whether a `$(…)` is a command or a literal, nesting is counted rather than cut at the first
  `)`, and a head the string does not actually spell (`$RUNNER hook.py`) is refused instead of
  being reported as a binary called `$RUNNER`. The supported grammar is deliberately narrow: a construct
  outside it — a wrapper carrying its own options, a loop, a backtick, arithmetic, a function
  definition, a `[[ … ]]` conditional, or the shell-dependent `time` — is refused outright rather
  than read incompletely, or confidently wrongly, and reported as clean. What the declaration does *not* yet cover is deliberate and
  tracked as **A20**: `git` is needed by `akmon init --mode submodule` and `--mode subtree` — not
  by `vendored` or `package` — while the declaration scopes it to the Codex route.
- **The four version carriers are now joined at release time (C54).**
  `tools/release/release_check.py --check` reads `pyproject.toml`'s `version`,
  `src/akmon/__init__.py::_STATIC_VERSION`, the topmost `CHANGELOG.md` heading and the git tag
  set, and reports through the shared envelope. A **non-final** version (the full PEP 440 set —
  `.devN`, `aN`/`bN`/`rcN`, `.postN`, `+local`, and their combinations) requires a topmost
  `## Unreleased`; a **final** `X.Y.Z` requires the topmost *released* heading to equal it, so a
  matching heading further down no longer passes; the two version literals must be **literally
  equal**. A final version whose tag already exists is a **warn** (a retag is legitimate owner
  work), and a `vX.Y.Z` tag with no `## vX.Y.Z` heading is a **warn** (tags are immutable, so a
  historical gap can never go green). Nothing here passes quietly: a rule whose input is absent
  — no version literal at all, no `CHANGELOG.md`, no `git` — emits an explicit skip finding
  instead of a clean pass. Comparisons normalize first: a leading `v` is a spelling, and a
  `git describe` distance means the tree is *past* that tag rather than at it. `vX.Y.Z` stays the
  release tag's only admissible spelling: a version-shaped tag without the prefix is reported as
  `release.tag-spelling` and excluded from both git-dependent rules, rather than dropped in
  silence by a filter that would hide it from them and say nothing.

- **The standard now ships a JavaScript side, and it is not usable yet (C103; ADR 0020 D01/D05).**
  `js/` joins the standard tree both carriers ship: the wheel force-includes it as
  `akmon/_tree/js/`, the new root `package.json` names it in `files`, and mode `vendored` mounts it
  like any other member — so a project that bumps to this release sees a larger `_aitna/akmon/` and
  an extra top-level `js/` in `akmon verify`'s tree walk, with **nothing to configure and no command
  changed**. What is in it is the shared foundation (the ported `common/` readers, checks and the
  pinned TOML parser) plus the conformance corpus's second mouth; `bin.akmon` is a **stub** that
  prints `NOT_PORTED` and exits 2, because the CLI lands in C105 — a Node consumer has no reason to
  run it and no reason to expect it to work. Hooks keep running from Python until C104.
  The mount deliberately carries no `*.test.mjs`: a mounted file sits inside the project's own root,
  which `node --test` and `eslint` scan by default, so a vendored project's test command would
  otherwise run akmon's suites and report failures it cannot act on (measured,
  [M116](https://github.com/akumidv/ai_akmon/blob/main/meta/MEASUREMENTS.md)); since C118 the wheel and the npm package drop them too.
- **The hooks run from `node_modules/akmon` without Python (C104; ADR 0020 D05).** All nine hook
  entry points — `analysis-guard`, `role-on-code`, `session-start-agent`, `git-commit-guard`,
  `delegation-nudge`, `gate-audit`, `delegation-log`, `model-routing` and Codex's `codex-hook` — have
  JavaScript twins under `js/hooks/`, held to the Python by the shared hook scenarios and unit
  tables. A Node project's generated wiring spells them
  `node "<anchor>/node_modules/akmon/js/hooks/<script>.mjs"` (Codex:
  `…/codex-hook.mjs <advisory>`); the measured hook latency is p50 145–152 ms against the
  Python's 178 ms ([M124](https://github.com/akumidv/ai_akmon/blob/main/meta/MEASUREMENTS.md)).
  For a Python project the one visible change is in `sync`: it now recognises a Node-wired entry as
  akmon's own and replaces it on a mode switch instead of leaving it running beside the new one.
- **A Node project attaches and is kept in line by `npx akmon` alone (C105; ADR 0020 D05).** The
  `bin.akmon` stub is gone: `init`, `sync`, `verify`, `check`, `path`, `hook` and `version` run on
  node, in package mode (the mounted modes follow in C129, below). `npx akmon init` attaches without a repository probe, records
  `mount = "package"` and `ecosystem = "node"`, writes the Node variants of the akmon block and
  `.gitignore` (`node_modules/`, no dev-layer venv), detects the package manager (`packageManager`,
  else the lockfile, else npm) and writes a CI workflow with no Python in it (`setup-node` or
  `setup-bun`, the install, `<exec> akmon sync --check`, `<exec> akmon verify --strict`); it runs
  `sync` and the model-routing initializer in the same process. The JS `verify` adds the Node
  findings: `hooks.launcher` (an error for Yarn Plug'n'Play, a `node_modules/akmon` hoisted into an
  ancestor, or none at all) and `package.dev-pin` (akmon in `dependencies` is an error; no pin, or a
  range, tag, `workspace:`, `file:` or URL in `devDependencies`, is a warn naming the value and
  `npm install -D -E akmon@<version>`). The `ecosystem` key is new in `.akmon.toml`; absent, it
  means `python`, so no existing record changes. Each implementation refuses the other's record
  with exit 2 and one line naming the command to run instead: the Python `init`, `sync`, `verify`
  and `update` on `ecosystem = "node"` (`npx akmon …`), the JS commands on a record that does not
  name `ecosystem = "node"`. Where the two twins knowingly differ is listed in
  [`DIVERGENCES.md`](https://github.com/akumidv/ai_akmon/blob/main/meta/conformance/DIVERGENCES.md).
- **`npx akmon init` records the Node project's own linters and analyzers for `akmon check`
  (C109; ADR 0020 D07).** It reads ESLint (`eslint.config.*`, `.eslintrc*`,
  `package.json#eslintConfig`), Biome (`biome.json[c]`), oxlint (`.oxlintrc.json`), Prettier
  (`.prettierrc*`, `prettier.config.*`, `package.json#prettier`) and `tsc` (`tsconfig.json`), and
  records each under `[check]` through the manager's run prefix (`npx --no-install`, `pnpm exec`,
  `yarn`, `bunx --no-install`) — `tsc` as `<run>tsc --noEmit -p .`, without `{files}`. A record
  that already has `[check]` is left alone; `package.json` `lint`/`typecheck` scripts are named in a
  next step, never recorded.
- **akmon's JavaScript/TypeScript rules as a standard oxlint configuration, and `--checks akmon`
  on Node (C110; [ADR-0020/D09](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0020-node-consumers-js-implementation.md#d09--the-javascripttypescript-ruleset-oxlint-and-akmons-own-tooling)).**
  `profiles/oxlint.json` holds ESLint's `recommended` as oxlint names it plus the Google style
  rules a linter can check (the rules `tsc` already checks are off for TypeScript files);
  `profiles/js.md` holds the ones no linter checks, and `ARCHETYPES.md` maps JavaScript/TypeScript
  to it. A Node project with no linter now defaults to `akmon`: `init` writes `.oxlintrc.json`
  extending `./node_modules/akmon/profiles/oxlint.json` with `env` `browser` and `node` (a step
  says to narrow it — `extends` does not carry `env`), records `oxlint {files}` first, and names
  the install step when `package.json` does not declare oxlint. An existing `.oxlintrc.json` is
  never edited; a step names the `extends` line it lacks. A project with ESLint, Biome or oxlint of
  its own still defaults to `own`. akmon's own JavaScript moved from ESLint to oxlint and oxfmt
  (internal; nothing for a consumer to do).
- **`akmon init` writes the language-profile import (C127).** A fresh `AGENTS.md` akmon block
  now carries `@<AITNA_ROOT>/.akmon/profiles/python.md` (mounted: `@<AITNA_ROOT>/akmon/profiles/…`)
  for a `pyproject.toml` or `--language python`, and `js.md` for a `package.json` or
  `--language javascript|typescript`; a mixed project gets both, Python first. An unknown language
  writes none and keeps the classify step, which now names only what is still missing.
- **`akmon verify` checks the language-profile import (C127).** `agents.profile-import` warns on
  an import that resolves to nothing (a prefix wrong for the record's mount, or a profile the
  standard does not ship); `agents.language-profile` warns when the record or a manifest names a
  language whose profile `AGENTS.md` does not import. Each finding names the exact line.
- **A Node repository attached in a mounted mode runs akmon's JavaScript implementation, with no
  Python (C129; ADR 0020 D02 as amended).** A `submodule`, `vendored` or `subtree` record that
  names `ecosystem = "node"` is served from the mount: the CLI runs as
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs`, the hooks as
  `node "<anchor>/<AITNA_ROOT>/akmon/js/hooks/<script>.mjs"`. The first attach needs no Python
  either: `npx github:akumidv/ai_akmon#vX.Y.Z init --mode submodule` (`--mode vendored` likewise;
  `--mode subtree` prints the `git subtree add` to run, as the Python does). `init` records
  `ecosystem = "node"`, writes the Node variant of the mounted akmon block and a CI workflow that
  runs the mount's CLI after `setup-node`, records the project's own JavaScript checks (oxlint
  extending `./<AITNA_ROOT>/akmon/profiles/oxlint.json` when it has none), and offers — never
  writes — a `package.json` script `"akmon": "node <AITNA_ROOT>/akmon/js/akmon/cli.mjs"`. A
  vendored Node mount also carries `src/akmon` and `package.json`. `update` follows the Python per
  mode: `submodule` fetches the release tags into the mount and runs `init --ref`; `subtree` and
  `vendored` print the commands (a vendored move to another release prints that release's `npx`
  init). A JavaScript CLI that is not the mount's own (an `npx` copy, a global install) hands
  `sync`, `verify`, `check`, `path`, `hook` and `tool` over to the mount's `cli.mjs`, with the
  version-skew notice.
- **Both CLIs take `--ecosystem {python,node}` (C129).** The record's `ecosystem` decides which
  implementation serves a project. A first mounted attach infers it from the files: `package.json`
  with no Python files is `node` — Python files being a `pyproject.toml`, `setup.py`, `setup.cfg`,
  `requirements*.txt`, `Pipfile`, `uv.lock` or `poetry.lock` at the root, or a `*.py` file git
  tracks outside `<AITNA_ROOT>` and `node_modules` (a walk that skips dot-directories when the
  project is no git work tree); a repository with both stays `python` unless `--ecosystem node` is
  given. A record never moves back from `node` to
  `python`.
- **`init --ecosystem node` moves a Python-mounted record to the JavaScript implementation
  (C129).** The JavaScript `init` rewrites the record (`ecosystem = "node"`) and the hook wiring
  (node on the mount's `js/hooks` instead of python3 on its `hooks`), decides `[check]` again only
  when it holds exactly akmon's ruff default, names a `ruff.toml` that is byte for byte akmon's
  template for removal (it never deletes it), and its closing steps say the Codex `/hooks`
  approval of the rewritten entries is voided. A submodule or subtree mount runs it from the mount
  (`node <AITNA_ROOT>/akmon/js/akmon/cli.mjs init --ecosystem node`) at this release or later: a
  mount that predates the switch is refused before anything is written, naming the update to run
  first. A vendored one switches through `npx` at a release that has the switch — the newer of the
  recorded and the running release, network access required — because a Python-vendored copy
  lacks the JavaScript CLI's data; run directly, that copy's `cli.mjs` answers one line naming the
  missing file and that command. The Python `init --ecosystem node` on a Python record prints that
  command and exits 2.
- **`akmon verify` names a Python-only setup in a project with no Python (C129).**
  `check.ruff-without-python` (both implementations) warns when the `ruff.toml` `akmon init`
  writes sits, unchanged, in a project with `package.json` and no Python files; an edited ruff
  configuration is never named. `attach.mount-ecosystem` (the Python `verify`) warns when a mount
  runs on the Python implementation in such a repository, and its fix is the switch above.

### Changed
- **The Python `init` no longer sets up ruff in a project with `package.json` and no Python
  files (C129).** With no linter found and no `--checks`, it records an empty `[check]` and
  names the project's own JavaScript checks as a next step, without a prompt; `--checks akmon`
  still sets up ruff.
- **An explicit `--checks` decides an empty `[check]` again (C129, both implementations).** A
  realign keeps a `[check]` table as it is, but a table that records nothing is decided once more
  when `--checks` is given — so after the move to the JavaScript implementation,
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs init --checks own` detects the project's JavaScript
  checks. A table that names checks is still kept.
- **A refusal of a Node record names the command that serves it (C129).** The Python `init`,
  `sync`, `verify` and `update` refusing a mounted `ecosystem = "node"` record name
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs` instead of `npx akmon`. The JavaScript commands no
  longer refuse a mounted record as such, only one that does not name `ecosystem = "node"`; the
  JavaScript `init` refusing a Python mount in a repository with `package.json` and no Python
  files names the switch (`init --ecosystem node`).
- **The gate-audit hold is keyed by the counted material (C25).** The Stop hook holds a review or
  architect turn once per distinct Findings/Options content in a session; it used to key on role
  and count.
- **The `quant-derivation` floor is the corridor's boundary (C32).** The registry's new
  `"floor": "orchestrator_floor"` resolves to the vendor's `selection_policy.orchestrator_floor`,
  so a healthy binding no longer shows a permanent ⚠. Check: re-run
  `akmon tool model_routing/init` (the registry hash moved).
- **delegation-log's per-call warnings reach the model as well as the owner (C32, C33).** The
  role/task-kind, task-kind floor and unlabelled-zone warnings keep the owner's text in
  `systemMessage` and add a directive for the orchestrator in
  `hookSpecificOutput.additionalContext`. A call with no warning is unchanged.
- **`coverage_map` matches zone labels case-insensitively and refuses a plan with no labels
  (C33).** It exits 2 when `--zone-plan` is given but no delegation in scope carries a label. A
  zone label starts with a letter or digit and holds only letters, digits, `-`, `_` or `.`.
- **A Node project may pin akmon to a release tag of the git repository (C120).** `verify`'s
  `package.dev-pin` accepts a git dependency whose ref is an exact release tag —
  `github:akumidv/ai_akmon#vX.Y.Z`, the `gitlab:`/`bitbucket:`/`<owner>/<repo>` shorthands and
  `git`/`git+https`/`git+ssh` URLs with `#vX.Y.Z` — as an exact pin, so `verify --strict` passes on
  it before the first npm publish. A branch, a `#semver:` range, a commit, no ref or a tarball URL
  still warns, and the warning's fix now names the release-tag install too.
- **`release_check --state --subject akmon` reads the right tree, or refuses (C120).** It reads
  the mounted `<AITNA_ROOT>/akmon`, else the running akmon tree, so it now works inside an akmon
  clone. Where that tree carries no `meta/` (a package carrier), it exits 2 with one line saying
  where the development record lives, instead of a summary of `(missing)` lines and exit 0.
- **The wheel, the npm package and a `vendored` mount carry no `meta/` and no test files (C118,
  [ADR 0009](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0009-packaging-package-carrier-and-mount-modes.md#amendment--the-installable-carriers-ship-no-meta-c118)).**
  akmon's development record (decisions, designs, measurements, reviews, experiments, tests, the
  conformance corpus) and `js/**/*.test.mjs` leave the installable carriers; `submodule` and
  `subtree` mounts, being the git tree, keep `meta/`. Nothing shipped reads `meta/` at runtime;
  shipped documents link into it by `https://github.com/akumidv/ai_akmon/blob/main/meta/…`. A
  fresh `vendored` copy has no `_aitna/akmon/meta/`, but re-running `init --mode vendored` over an
  existing mount re-copies only the standard's members and leaves an old `meta/` in place:
  `akmon verify` warns about it (`layout.vendored-leftover`, one warning per top-level entry of a
  `vendored` mount the carrier does not ship; never in a `submodule`, `subtree` or `package`
  project), and you remove `_aitna/akmon/meta/` by hand if you want the mount to match.
- **Tool reports are named by task and ordinal, not by a timestamp (C114).** `gate_pack`,
  `second_opinion`, `coverage_map` and `stats` (Python and JS) write `[<task>-]<base>-<n>.md`
  (`<gate>-<kind>`, `<gate>`, `coverage`, `stats`) instead of `<base>-%Y%m%d-%H%M%S.md`, `n` one
  past the highest ordinal under that exact prefix; each takes an optional `--task <id>` (a
  `--task` with no usable characters is a usage error), and `--out` still wins. A script that globbed the old stamped names must match the new ones. JS
  exports: `gate_pack` exposes `reportDir`/`reportPrefix` instead of `stamp`/`reportPath`,
  `second_opinion` `reportPrefix` instead of `reportPath`.
- **`second_opinion` refuses a `report_dir` outside the project (review C9).** A `report_dir`
  in the registry or the project's routing overlay that resolves outside the project root is now
  refused by both the Python and the JS tool with exit 2, before the provider runs and before
  anything is written; the `report:` line names the resolved path. An overlay that pointed reports
  elsewhere points them inside the project instead.
- **`profiles/oxlint.json` no longer sets `env.es2024` (M132).** oxlint defines the ECMAScript
  globals without it, and `extends` never carried an `env` into a project anyway: a project that
  extends akmon's rules states its own `env` in its `.oxlintrc.json`, as the one `init` writes
  does. Nothing to change for a project that already does.
- **The model-routing hook no longer re-reads the whole session transcript on every prompt
  (A19/C93/D2-50).** Both transcript scans read from the end and stop at the last main-chain turn
  or role declaration, and `model-routing` reads once per run instead of twice: on a 33.6 MB
  transcript one run fell from 755 ms to 0.3 ms. The answers are unchanged, except that a
  transcript line that is not UTF-8 is now skipped instead of silencing the hook. A session that
  never declares a role still reads the whole transcript on each delegation.
- **`self_ci --strict` passes: the Claude commit guard and delegation nudge record a measured
  crash posture (C90/D2-47).** The two `matrix.unqualified-effect` warns are gone. On Claude Code
  2.1.270 a crashing hook — answered by the C87 guard with exit 0 and a notice, or dead with exit
  1 — lets the call run on `Bash`, `Read`, `Edit`, `Write` and `Agent`, so both rows say
  `fail-open`. The named exemption that carried them (D2-29) is removed: an `ask`/`deny` claim
  over an unmeasured crash posture is now an error everywhere.
- **The delegation nudge weighs calls and fires later (C88/D2-46).** Replayed over recorded
  sessions, the old rule — every edit, shell or read call worth 1, advisory at 10, ask at 20 —
  fired in 10 of 11 sessions, and outside the interactive default mode its ask is a deny, which
  fell on a plain read 3 times. Now an edit or shell call counts 1 and a read ½, the first 8
  calls after a delegation count nothing, the advisory comes at 30 and the ask at 120, and a
  read never carries the ask — the next edit or shell call does. New env
  `KEYSTONE_DELEGATION_GRACE`; the two threshold variables keep their names.
- **A crashing akmon hook is reported to the owner (C87/D2-45).** Before, five hooks turned an
  exception into a stderr line nobody sees, and four did not catch it at all. Now every hook
  entry point catches a crash, lets the action go ahead, and says so. On Claude Code the owner
  gets a notice (`⚠ akmon: the <hook> hook failed (<class>) …`, naming `akmon verify`) that the
  model never sees. On Codex the hook exits 1, which Codex shows as `Failed`. The stderr line
  names the hook and the exception class only; it no longer carries the exception text.
- **`CAPABILITIES.md` cites the Codex 0.153.4 re-measure (C85).** On codex-cli 0.153.4 a Codex
  child fires `SubagentStart`/`SubagentStop`, and `additionalContext` returned from
  `SubagentStart` reaches it, so the matrix no longer rests on "no SubagentStart dispatch"
  (measured on 0.146.0) or calls the subagent payload unverified; the generic-subagent row now
  names 0.153.4. Nothing on 0.153.4 produces `SessionStart` `source=clear` (`/new` arrives as
  `startup`); the generated matcher keeps `clear`. No wiring changed: akmon still wires no Codex
  `SubagentStart`, delegation log or deny.
- **Skill stubs now carry their source's frontmatter and are written for Codex too (C79/D2-41).**
  `sync` writes each skill's stub into `.claude/skills/<name>/SKILL.md` **and**
  `.agents/skills/<name>/SKILL.md`: the source `SKILL.md`'s frontmatter copied verbatim (the
  generated banner is a YAML comment on its line 2), then the usual pointer. Before, the stub had
  no frontmatter: Claude Code listed every skill under its bare name, so no description reached
  its selector, and Codex — which reads `.agents/skills`, as do Copilot, Gemini CLI and Cursor —
  refused to load a stub without frontmatter and had no stubs anyway. The shipped `release` and
  `stats-digest` descriptions now state the expected result, then the trigger.
- **`tools/model_routing/coverage_map.py` requires a scope (C76):** pass `--session <id>` or
  `--all-sessions`. A run that names neither now exits 2. It used to union every session in the
  log silently, so one round's worker could hide a zone another round never touched. The summary
  names the session set either way (`scope: …`). A script that calls the assembler without a scope
  must add one.
- **Context-pressure warnings are a share of a recommended context budget — the active context of
  a session intended to carry one task — not the model's window (C23/D2-38, C80/D2-42).** The
  model-routing hook speaks at two levels of `context_pressure.recommended_max` (200000 by
  default, a configurable owner policy): **info** at `info_ratio` 0.85 —
  `ℹ context pressure: ~86% of the recommended 200k budget — /compact` — and **warn** at the
  budget itself — `⚠ context pressure: ~100% of the recommended 200k budget — /compact; new task:
  /new`. The reminder is shown to the owner only (`systemMessage`); the model no longer receives
  it. Each level speaks once (warn also when the fill jumps straight past 100%), nothing repeats past the
  budget, and a fill below the info level starts over, whatever lowered it.
  `AKMON_CONTEXT_RECOMMENDED_MAX` (a positive integer) overrides the maximum per user or per
  project — the shell, or `env` in Claude Code's user or project settings. On a model with a
  larger window the share can pass 100%. The registry changed (see Migration), which changes the
  registry hash: the routing binding goes stale once and the bump's `akmon init` rebinds it.
- **A bump now runs `akmon init` before `akmon sync` (C78/D2-36).** Installing the pin is not
  aligning to it. `sync` refreshes the generated pointers and, in mode `package`, restamps
  `akmon_version` in `<AITNA_ROOT>/.akmon.toml` with the installed version. `init` runs that sync,
  then reinitializes the model-routing binding, and advances `last_realign` only after both stages
  and the package-pin gate succeed. Existing `AGENTS.md` blocks and existing CI workflows remain
  hand-owned: `init` preserves them and reports the applicable manual next steps. A release that moves the routing
  registry invalidates its binding by `registry_hash`, which `sync` cannot rebind. Both bump
  procedures in [BOOTSTRAP.md](BOOTSTRAP.md) §E now run it — the mounted one through `uvx` when the
  project has no package installed, since `init` dispatches the work to the mount either way — and
  §A no longer tells you to write `last_realign` by hand. A bare `akmon init` reuses a valid mount
  mode already recorded for the project.
  - **`akmon verify` reports a pin that outran its realign** as `attach.realign` (error): the
    record says the project sits on one version and was last aligned to another. Version
    spellings are normalized first, so a mounted `git describe` record and a package-mode PEP 440
    record compare, and a mount sitting N commits past its tag is not read as a missing realign.
    The neighbouring fact — a pin the project has not even synced to — stays `akmon sync --check`'s
    to report; it plans that same file. **Mode `package` only, in effect:** in the mounted modes
    nothing restamps the pin after `git submodule update`, so a skipped realign leaves both keys
    agreeing on the old version and this check cannot see it — run `akmon init` as the bump
    procedure says.
  - **A realign no longer needs the network.** `akmon init` on a project that already has
    `<AITNA_ROOT>/.akmon.toml` takes the version it names in links and pin instructions from the
    installed package instead of asking the akmon repository for its latest release tag. Only a
    first package-mode attach without `--ref` still does (`git ls-remote` to GitHub); offline it
    stops with exit 2 — pass `--ref <tag>`.
  - **The CHANGELOG delta-check window opens at `last_realign`, not `akmon_version`.** In mode
    `package` `sync` moves `akmon_version` to the target the moment it runs, so it cannot anchor
    the window it is meant to open. `last_realign` is where the project actually sits.
- **The generated `k_*` delegate definitions are per-user and gitignored** — this was already
  true of `.gitignore` and of the design notes, and is now what the routing initializer and
  `tools/README.md` say too (they called them "committed"). Their frontmatter pins each delegate
  to a model chosen for the current session's orchestrator, and the SessionStart hook rewrites
  them when it changes, so committing one commits somebody else's session. Nothing to do unless
  your project committed them: delete them from the index and let the hook regenerate.
- **Mode `package` no longer puts an executable surface in the consumer repo (C77/D2-35).**
  `akmon sync` used to copy ~20 files into `<AITNA_ROOT>/.akmon/` — the hooks, the `common`
  package they import, the model-routing library and its `registry.json`, the D2-ledger tool —
  and rewrite all of them into the project's history on every version bump. They were never a
  second implementation: the same files are installed beside the consumer inside the wheel. Now
  the generated vendor wiring calls `"<project-root>/.venv/bin/akmon" hook <name>` and the hooks
  run from the package. **Only the guardrails your `AGENTS.md` actually `@`-imports are still
  materialized** (at `<AITNA_ROOT>/.akmon/guardrails/`), because `AGENTS.md` is a committed file
  and the only path from it into the package carries the venv's Python version — and an
  `@`-import that does not resolve reports nothing. Mounted modes are unchanged.
  - **Those copies now say when they have gone stale.** A pin bump installs the new hooks the
    moment the dependency resolves — they run from the package — while the guardrails in your
    repository stay on the previous release until you run `akmon sync`. `sync --check` and
    `verify` catch that on a commit; **SessionStart** now catches it in the session, naming the
    files and asking for `akmon sync` plus a **new session** (the `@`-import is expanded once, at
    session start, so a mid-session sync changes nothing already in context). Silent when the
    release left the guardrails alone: the comparison is against the tree the hooks run from, not
    a version string. No wiring change — it rides the SessionStart logic both vendors already
    call.
  - **Mode `package` now requires a virtualenv inside the project root.** The wiring is a
    committed file every developer runs, so it cannot carry an absolute path to one person's
    venv. `akmon verify` reports a missing `.venv/bin/akmon` as an error (`hooks.launcher`),
    because a hook command with a missing executable fails *silently* — no stderr, no failing
    gate, just guardrails that stopped firing. `sync` never fails over it: the first attach runs
    `sync` before the pin is installed.
  - **Package-mode skill stubs and hook recovery instructions now reach the standard through
    `akmon path`.** They previously spelled a relative or absolute path into site-packages,
    which carries the venv's Python version (`.venv/lib/python3.13/…`) and breaks on the next
    interpreter bump.
  - **Hooks resolve their runtime tree from their own location.** This supersedes the
    record-vetoes-the-directory rule (C69/D2-26) for that one function; a stale mount from a
    prior mode still cannot shadow anything, because a tree that is not executing is not a
    candidate. `verify` also stopped skipping its hook check in package mode.
  - **`akmon.__version__` resolves lazily, and the CLI's import path was trimmed.** The wiring
    now calls the console script on the hottest tools of a session, so what the CLI imports is
    paid on every tool call: the version lookup (which walks every installed distribution),
    `importlib.resources`, `argparse` and `subprocess` are all reached only when actually
    needed. Measured on a real package-mode consumer, running a hook through `akmon hook` costs
    **+3.1 ms** over running the file directly.
- **One home for the shared utilities (C74/D2-33).** `bin/` is the launcher directory —
  `sync.py` and `verify.py` — and the stdlib-only modules every carrier imports now live in a
  package of their own: `common/{project_root,findings,runtime,versions}.py` — named for the rule
  that admits a module (shared by every carrier), not for its contents. In `bin/` they were
  reachable only by importing them under bare top-level names, which put four generic names into
  `sys.modules`: the packaged CLI had to rename `versions` to dodge a name a consumer's environment
  may own and pre-resolve each bare name with its own loader helper, and — because the hooks could
  not reach them at all — `hooks/hook_core.py` carried a second copy of the project-root walk.
  That copy is gone, and so is the last second definition of the dev-layer name: `hook_core` and
  the packaged CLI both ask the one owner. Consumers get the new directory from the same
  `git submodule update` / `akmon sync`; no command or path a project runs changed.
- **The release plan bumps the version before it stages anything (C54).**
  `release_check --plan vX.Y.Z` now prints the version bump as its first step, names **both**
  literals (`pyproject.toml` and `src/akmon/__init__.py`) and stages both explicitly, where it
  previously staged `CHANGELOG.md` alone and never mentioned a version. That omission is why the
  tree at tag `v0.3.0` still carried `0.3.0.dev0` — a procedure that keeps re-creating the
  mismatch makes any checker reporting it theatre, so the procedure moved with the check. It
  also names the step *after* the push: return both literals to the next `.dev0` and reopen
  `## Unreleased`, without which the tree sits at a released version whose tag exists and every
  later `--check` reports a re-release.
- **One owner decides how akmon spells a version (C54, carried forward from C61; C103).** The
  stdlib-only `common/versions.py` answers five questions — what part of a recorded string names
  the version, whether that version is a release, where it sits among releases, which of two comes
  first, and the npm carrier's spelling of it — and the CLI skew notice, the release-time join,
  `akmon init` and the npm manifest all ask it instead of deciding separately. Two of the five are
  limits a consumer can rely on: the ordering separates every step of the PEP 440 chain
  (`dev < a < b < rc < release`, where an earlier bucket called them all equal), and
  `semver_spelling` carries **only a final version or its `.devN`** — a pre-release step, `.postN`,
  `+local` or a `git describe` distance raises rather than spells, because SemVer §11 sorts the
  derived chain `alpha < beta < dev < rc` and would invert `dev` against the steps. No pre-release
  spelling was ever released, so no consumer has a call site to move.
- **One finding shape across every akmon check (C51).** `akmon verify`, `akmon sync --check`
  and akmon's own dev-layer checks now report through a single envelope —
  `severity · code · message · target · fix` — and print one canonical stdout line per finding in the form
  `SEVERITY code target: message → fix`. **The output format changed**: `verify` used to print
  `[warn] some message`, and it now prints e.g.
  `WARN gitignore.env-secrets .gitignore: .gitignore should include '*.env' and '!*.env.example' → Add '*.env' and '!*.env.example' to .gitignore.`
  Anything grepping that output has to move with it — match on the stable `code` slug rather
  than on message prose, which stays review-owned and may be reworded. `sync --check` moves
  from its `ok: <path>` / `would update: <path>` lines to the same envelope; `sync` in write
  and `--dry-run` modes keeps its `updated:` / `would update:` action log unchanged. Exit codes
  are unchanged: the strict-capable checks return 1 for errors and strict warnings; `sync` keeps
  2 for a planning error against 1 for drift and has no warning/strict stream. Child-process
  detail remains available on stderr after failure, while only a line-safe Finding enters stdout.
- **D2 owner gate (C63):** the ledger now distinguishes `Pending` owner review, `Approved`
  work awaiting a landing commit, and `Verified` work with a recorded landing sha. Use
  `d2_ledger.py approve <id>` before landing and `verify <id> --commit <sha>` afterward;
  pre-commit checks warn only for still-pending entries.
- **The vendor matrix now separates Codex capability from Codex delivery (C39/N7).** The
  table reports shipped akmon support, so the measured raw-harness route-level deny remains
  explicitly unshipped while D5 is not wired. Host-delivered Codex cells carry a `†`, and the
  note under the table records what the ordinary persisted, non-bypass path on codex-cli 0.149.1
  requires: a `[projects."<abs root>"]` entry for that exact root
  (trust does not inherit from an ancestor) plus a current `trusted_hash` per entry. Nothing
  in akmon changes — the claim does. Consumer-actionable half: a `sync` that changes an
  approved entry, *including a `matcher` its commands do not touch*, voids that group's
  approval, and the entries then report `enabled: true` while running nothing, silently.
  Re-approve with `/hooks` after every bump; the step is now in the package-mode procedure
  ([BOOTSTRAP](BOOTSTRAP.md) §F) as well as the mounted one. `akmon verify` still does not
  inspect that host state ([N7 evidence](https://github.com/akumidv/ai_akmon/blob/main/meta/reviews/n7-codex-hook-delivery.md)).

### Breaking
- **The Python `init` no longer attaches a Node repository in a mounted mode (C129).** A first
  mounted attach (no `<AITNA_ROOT>/.akmon.toml` yet) of a repository with `package.json` and no
  Python files exits 2 before touching anything and prints the JavaScript command to run
  instead — `npx github:akumidv/ai_akmon#<tag> init --mode <mode>`, or the mount's own
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs init …` when a submodule or subtree mount is already on
  disk. An existing record and its realign are unchanged. See Migration ("A script that attaches
  a Node repository through the Python CLI").
- **`verify` warns on a missing language-profile import (C127).** An existing consumer whose
  `AGENTS.md` predates this release gets `WARN agents.language-profile`, and
  `akmon verify --strict` exits 1 until the profile import line the finding names is added; a
  package attach that spells the import `@_aitna/akmon/profiles/<name>.md` also gets
  `agents.profile-import`. See Migration ("Every project: add the language-profile import
  `verify` names").
- **The Python language rules moved from `guardrails/python.md` to `profiles/python.md`
  (C89/D2-48).** An `AGENTS.md` that still imports `guardrails/python.md` fails `akmon sync`
  (exit 2) and `akmon verify` (`pointers.generated-plan`) with a message naming the replacement
  line. In package mode `sync` materializes the imported profile at
  `<AITNA_ROOT>/.akmon/profiles/`. This requires a pre-1.0 `x` bump.
- **The skill frontmatter contract is the Agent Skills format (C79/D2-41).** `verify` now requires
  `name`, `description` and `metadata.owner`, and no longer requires `when_to_use`. A skill with
  a top-level `owner:` fails `verify` with `skills.required-fields` (`missing: metadata.owner`).
  New checks: `skills.name-format` (1–64 lowercase letters, digits and single inner hyphens),
  `skills.description-length` (at most 1,024 characters) and `skills.frontmatter-yaml` (an
  unquoted value containing ` #`, which Claude Code and Codex cut there, or `: `, which the Agent
  Skills validator rejects).
- **Python 3.11 is now the single runtime floor (C68/D2-34).** Python 3.9 and 3.10 are
  unsupported for both the package and every shipped venv-free entry point. Before adopting this
  release, make both `python3 --version` on the generated-hook host and the interpreter used to
  install/run `akmon` report 3.11 or newer; then rerun `akmon sync` and
  `akmon verify --strict`. This requires a pre-1.0 `x` bump.

### Migration
- **A Node repository on a Python-run mount: move it to the JavaScript implementation (C129,
  optional).** `akmon verify` names it (`attach.mount-ecosystem`). The switch needs a mount or CLI
  at this release or later. A submodule or subtree mount is updated to this release first (a
  submodule: `git -C <AITNA_ROOT>/akmon fetch --tags && git -C <AITNA_ROOT>/akmon checkout <tag>`;
  a subtree: `git subtree pull`), then runs
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs init --ecosystem node`; a vendored mount runs
  `npx github:akumidv/ai_akmon#<tag> init --ecosystem node` with `<tag>` this release or later
  (network access required). Then re-approve the Codex hooks with `/hooks`, have the JavaScript
  implementation detect the project's checks with
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs init --checks own` when `[check]` is empty, and remove
  `ruff.toml` if a closing step names it. Check:
  `node <AITNA_ROOT>/akmon/js/akmon/cli.mjs verify --strict`.
- **A script that attaches a Node repository through the Python CLI in a mounted mode: add
  `--ecosystem python` to keep a Python-run mount (C129).** Without it the Python `init` exits 2
  and names the JavaScript command (see Breaking).
- **Every project: add the language-profile import `verify` names (C127).** An `AGENTS.md`
  written before this release gets `WARN agents.language-profile`, and `akmon verify --strict`
  exits 1 until the line the finding names is added after the `_common.md` import. In a package
  attach, an import spelled `@_aitna/akmon/profiles/<name>.md` must become
  `@_aitna/.akmon/profiles/<name>.md`. Check: `akmon verify --strict`.
- **Every Python project: re-point the language import, then sync (C89/D2-48).** In the
  `AGENTS.md` akmon block replace `@_aitna/.akmon/guardrails/python.md` with
  `@_aitna/.akmon/profiles/python.md` (mounted: `@_aitna/akmon/guardrails/python.md` with
  `@_aitna/akmon/profiles/python.md`), run `akmon sync` — in package mode it writes
  `_aitna/.akmon/profiles/python.md` and removes the old copy in the same run — and commit the
  result. The bump's `akmon init` then records what `akmon check` runs — the
  project's own linter by default (`--checks own`); run `akmon check` once to see where the project
  stands before the pre-commit step starts on it.
- **Every project with its own skills (`skills/`, `<AITNA_ROOT>/skills/`): reshape each
  `SKILL.md` frontmatter, then sync (C79/D2-41).** Move `owner: <x>` under a `metadata:` block
  (`metadata:` on its own line, then `  owner: <x>`). Put the trigger ("Use when …") in
  `description`, after the expected result, and delete `when_to_use` if it only repeats it — only
  Claude Code reads that key. Double-quote any value that contains `: ` or ` #`. Then run `akmon sync` and
  commit the rewritten `.claude/skills/` stubs and the new `.agents/skills/` directory; `akmon
  verify --strict` confirms the contract. Check: `verify` reports no `skills.*` error.
- **Projects overlaying `context_pressure` in `<AITNA_ROOT>/model-routing.json`: rename `window_default` →
  `recommended_max` and `windows` → `recommended_max_by_alias` (C23/D2-38).** The old keys are no
  longer read; an overlay that still sets them silently falls back to the 200000 default. Projects
  without an overlay have nothing to do beyond the bump's `akmon init`.
- **Every consumer: run `akmon init` once as part of this bump, before `akmon sync`.** In mode
  `package`: if the installed pin has not yet been synced into `<AITNA_ROOT>/.akmon.toml`,
  `akmon sync --check` reports that record drift, and if `sync` restamps the pin without a
  preceding realign, `akmon verify` then fails with `attach.realign` because the recorded pin is
  newer than `last_realign`. In the mounted modes no check flags a skipped realign — run it anyway. `init`
  preserves existing hand-owned `AGENTS.md` and CI text and reports any manual next steps. It
  runs `sync`, reinitializes model routing, and advances `last_realign` only after both stages
  and the package-pin gate succeed. Codex users: the usual `/hooks` re-approval applies if `sync`
  changed the wiring.
- **Package-mode consumers: re-run `akmon sync` once and commit the deletions.** The bump removes
  `<AITNA_ROOT>/.akmon/{hooks,common,tools}/` — including the emptied directories and the
  `__pycache__` a hook run left behind — and rewrites `.claude/settings.json` and
  `.codex/hooks.json` to call `akmon hook`. It finishes in one run. Two preconditions, both
  reported if unmet: the akmon dev pin must be **installed into a virtualenv inside the project
  root** (`akmon verify` → `hooks.launcher`), and the pin itself must be declared in a dev group
  (`verify` → `package.dev-pin`). Codex users: the rewritten `.codex/hooks.json` voids the host
  approval of every changed group — re-approve with `/hooks` after the bump, as after any bump.
- **`registry.json` second-opinion keys moved (C57).** `second_opinion.cli` is now
  `second_opinion.harness` and `second_opinion.invoke` is now `second_opinion.operation`; both
  refer by name into the single command owner in `common/runtime.py`, which spells the executable
  and the operation prefix. The ownership is that narrow on purpose: `model_flag` and `report_dir`
  stay in the registry and are unchanged, and `routing.second_opinion_command` still appends the
  model flag and the prompt after the prefix, because a model pin is policy rather than a fact
  about how a vendor's CLI is invoked. A project that overrides
  either key in `<AITNA_ROOT>/model-routing.json` must rename it. Because the change moves
  `registry_hash`, **every consumer's local model-routing config goes stale**: re-run the
  routing initializer (`python3 <tree>/tools/model_routing/init.py`) after the bump — the
  SessionStart hook reports the staleness until you do.
  - **A project routing overlay carrying the retired `cli`/`invoke` keys is now refused, not ignored.** The overlay is deep-merged *over* the shipped registry, so the retired pair does not displace `harness`/`operation` — it sits beside them and the config looks complete while stating one command twice. `verify` names the overlay file and the vendor. **The initializer does not fix this for you** — the overlay is hand-owned input it reads, not an artifact it writes. Edit `<AITNA_ROOT>/model-routing.json` by hand: delete the `cli` and `invoke` keys from each `second_opinion` object and leave the rest of it alone. The merge is recursive, so an overlay never replaces a whole object — `harness`, `operation` and `report_dir` are inherited from the shipped registry unless the overlay deliberately overrides one, and copying them in creates a local pin that silently stops tracking akmon. Keep only the values you mean to override, *then* re-run the initializer to regenerate the local config against the new `registry_hash`.
- **Breaking v0.4 consumer realign:** put the direct phrase `delegation is the default`
  in the root `AGENTS.md` akmon block, run `akmon sync`, then `akmon verify --strict`.
  A nested `@.../_common.md` line remains a pointer for compatible harnesses but does not
  deliver load-bearing instructions to Codex.

### Fixed
- **A symlink loop on a project path is refused on Python 3.13 too (M154).** 3.13's
  `Path.resolve()` answers a loop unresolved where 3.12 raises; root discovery and the
  always-loaded import chain now raise `RuntimeError("Symlink loop from …")` on every supported
  interpreter, as the JavaScript implementation does.
- **`release_check --plan` prints its `cd` only for a mounted akmon tree (C130).** In akmon's own
  repository the plan no longer opens with `cd _aitna/akmon`; a consumer's mount is named by its
  real `<AITNA_ROOT>/akmon` path.
- **Diagnostic markers no longer stay silent on a planted or skewed path (C36).** A marker dated
  more than 60 s ahead of the clock is stale; only a regular file the current user owns, read with
  `lstat`, counts as a claim; a marker that vanishes mid-claim is claimed again; an unreadable
  existing marker emits.
- **The conformance recorder writes `[expected]` keys before its sub-tables (C128).**
  `meta/conformance/runner.py --record` writes `file_absent` ahead of the `[expected.*]` tables
  (development tooling; nothing ships).
- **A realign keeps `--checks none` and `--checks own` with nothing found (C123).**
  `akmon init --checks none` — or the same answer at the prompt — and `--checks own` when no
  linter configuration is found now record an empty `[check]` table in
  `<AITNA_ROOT>/.akmon.toml`, so `akmon update` (which re-runs `init --yes`) leaves the choice
  alone instead of setting up the default and writing `.oxlintrc.json` or a ruff `extend` into the
  project. `akmon check` and `verify` read the empty table exactly as no table. A record written
  earlier has no table and is decided once more on its next realign; to keep the choice, add an
  empty `[check]` table to it.
- **Hooks no longer hang on an over-long `cwd` (C121).** A payload `cwd` longer than 4096 UTF-8
  bytes (Linux's `PATH_MAX`) is refused before the project-root walk resolves it, and the hook
  takes its ordinary failure exit with one stderr line (`ValueError`), the same on Python and on
  Node — where a `cwd` of thousands of components used to keep the hook busy for minutes. The walk
  itself is now linear in the path's depth.
- **`second-opinion` on Python no longer crashes on a provider that prints invalid UTF-8 (C120).**
  The provider's output is read as UTF-8 with an undecodable byte replaced by U+FFFD, as the
  JavaScript twin reads it: the report is written and the provider's exit code returned, where the
  run used to stop with `UnicodeDecodeError`, exit 1 and no report.
- **The package-mode pin is read from multi-line arrays (C84):** `verify` and `init` now read
  the akmon pin from `pyproject.toml` as TOML. A pin written one requirement per line —
  `"akmon==0.4.0",` inside a multi-line `[dependency-groups]` or `dependencies` array, the
  shape `uv add --dev` writes — used to read as *no pin*: `verify` warned `package.dev-pin` over
  a correctly pinned project and `init` exited 1. A versioned runtime pin in a multi-line array
  is now an error, as the single-line form always was. Poetry inline-table and dotted-key
  spellings and the pre-group `[tool.poetry.dev-dependencies]` are read too. A `pyproject.toml`
  that is not valid TOML is reported as such — a `package.dev-pin` warn, and `init` exits 1
  naming it — instead of as a missing pin.
- **Coverage-map time bounds and row counting (C76):** `--since`/`--until` compare instants,
  not strings. A bare date covers its whole day — `--until 2026-09-02` used to drop every row of
  that day. A bound with no offset is read in local time. An unparseable bound, or a log row with
  no ISO timestamp in a time-scoped run, exits 2 and writes no map. The stats digest now counts
  exactly the rows the coverage map reads; a 3-field row used to count in the digest and not in
  the map.
- **Claude delegation model attribution (D2-5):** the console message and TSV record use the
  explicit call override, else the generated agent's recorded binding pin, else `-`. Semantic
  fallback and malformed or stale local ladders no longer appear as model names; host built-ins
  remain `-`. This field records the declared selection at delegation time, not an independently
  observed runtime identity.
- **Claude role/task-kind advisory (C20):** role declarations are recognized only as the first
  non-blank text of an assistant turn, so later inline and Markdown-prefixed examples no longer
  change the active role; canonical role names are case-normalized, and warning text now renders
  its allowed kinds deterministically. The check remains a conservative agent-level signal:
  silence proves an allowed overlap, not the intended kind of a mixed agent.
- **The hooks stop reading a tree the project no longer pins (C69/D2-26; superseded for the
  runtime root by C77/D2-35).** C69 made the recorded `mount` a veto over the directory check,
  which fixed a package-mode project binding a stale mount. C77 then removed the executable
  materialization that decision selected: `akmon_runtime_root` now reads the tree the hook is
  executing from. The C69 record reader and its other callers remain; only the runtime-root
  choice is superseded.
- **A malformed integration record no longer crashes the tools.** `read_akmon_toml` documented
  "absent or unreadable → empty", but let `tomllib`'s decode error propagate, so on Python 3.11+
  a broken `.akmon.toml` aborted `sync` and `verify` while 3.9 parsed the same file to a partial
  dict. It now falls through to the stdlib parser on a decode error — what it documents, and what
  keeps the two host Pythons answering alike.
- Project-root discovery has one owner (`common/project_root.py`), and a command that cannot find a
  root now says so instead of quietly using the current directory. Seven copies of the walk
  disagreed: three ignored `AITNA_ROOT` entirely and one could never find a package-mode project,
  so a gate pack could land under the wrong root indistinguishably from the right one (C73/D2-32).
- **A relocated dev layer is now followed everywhere it is read or written (C73/D2-32).** Four
  more sites still spelled `_aitna` past `AITNA_ROOT`: the coverage map's default output path,
  and the release check's akmon mount, its pinned `[test].runner` record and its dev-venv
  interpreter. A project with a relocated dev layer had its coverage map written into a
  directory it does not read, and had its pinned test runner silently replaced by discovery.
- **An unavailable second opinion now says why, and what is left (D2-1).** The gate printed one
  line — `skipped (ladder exhausted)` — which left the owner with neither a reason nor an
  option. It now names, per configured ladder step, the population that step had, and offers
  the one check that can still be run by hand: the same gate pack past a subagent on the same
  model in a fresh context. Its boundary is printed with it and is not separable from it — that
  removes anchoring on the author's own reasoning, not the shared model priors, so it is a
  self-check and must not be filed as a second opinion. The gate still refuses to run it
  automatically: a reviewer on the author's weights agrees confidently, which is
  indistinguishable from a review once it is in the report directory.
- **The session status line no longer promises a second opinion that will never run (D2-1).**
  It named the *configured* provider through `second_opinion_provider`, while the runner picks
  one by walking `second_opinion_policy.diversity_ladder`. On an installation the ladder cannot
  satisfy — a single vendor whose rungs do not differ from the reviewed model — every gate
  skipped the review while the status line still read `second-opinion=<harness>(on)`. It now
  resolves through the same ladder, reports `unavailable` with a warning when the ladder is
  exhausted and the gate is on, and names the model when the same-vendor rung pins one. The
  superseded `routing.second_opinion_provider` is removed rather than left as a second answer.
- **`akmon init` no longer points a consumer at a tag that does not exist (C54).**
  `_tag_for_version` classified a version by substring (`.dev`, `a`, `b`, `rc`, `+`), which
  missed `.postN` entirely: an installed `0.4.0.post1` produced links and a default ref of
  `v0.4.0.post1`, a tag no repository carries. It now asks `common/versions.py`, so anything that
  is not exactly `X.Y.Z` — including a two-segment `0.4` — resolves to `main`.
- **The two version literals disagreed in the shipped tree (C54, F9/1).** `pyproject.toml`
  declared `0.4.0` while `src/akmon/__init__.py` declared `0.4.0.dev0`, so a wheel built from
  this tree would have been named for a release the changelog does not describe. Both now read
  `0.4.0.dev0`, matching the topmost `## Unreleased` heading, and `__init__.py` no longer claims
  that the release pipeline cuts the real version from the git tag — under a static hatchling
  version the tag influences the built artifact not at all.
- **On Codex, a renamed file is now seen at its destination, not only at its source (C67).**
  `apply_patch` spells a rename as `*** Update File: <source>` followed by
  `*** Move to: <destination>`, and akmon's patch-path extraction read the
  `Add|Update|Delete File:` lines only. A file **moved into** a path a consumer lists in
  `[d2_ledger] sensitive_paths` — or into planning or code territory — therefore drew no
  advisory at all: the reminder was skipped in silence, since a hook with nothing to say and a
  hook that cannot see the path both print nothing. All three path-keyed PreToolUse advisories
  (role-on-code, analysis-guard, d2-ledger-reminder) now run over both endpoints of a rename.
  The rename literal is measured on codex-cli 0.149.1, not guessed
  ([N1/F4 evidence](https://github.com/akumidv/ai_akmon/blob/main/meta/reviews/n1-f4-codex-timeout.md)); it was rare enough that
  zero of 345 recorded real `apply_patch` calls contained one, which is why it went unseen.
- **Model-routing recovery names a tree that exists in package mode (C37, subsequently narrowed
  by C77).** The SessionStart
  status line and the "routing needs initialization" instruction both told the session to run
  `python3 <AITNA_ROOT>/akmon/tools/model_routing/init.py` — a path a package-mode consumer does
  not have, so the one instruction that unblocks a stale or missing routing config was
  unusable there. C37 first routed it through the materialized `<AITNA_ROOT>/.akmon/` tree;
  C77's execute-from-package amendment now names the executing tree through `$(akmon path)`.
- **`.akmon.toml` inline comments no longer end up inside the value (C37).** Three readers
  parsed that file and all three kept a trailing `# comment` as part of the value.
  `read_akmon_toml`'s pre-3.11 fallback made the exact shape BOOTSTRAP §C documents
  (`runner = "poetry run pytest"  # optional`) yield a different `[test].runner` on a 3.9/3.10
  host than on 3.11+, and the release check would have run the comment as part of the command.
  The two narrow mount readers — the CLI's dispatch and the model-routing initializer's tree
  resolution — read `mount = "package"  # …` back as `package"  # …`, i.e. not `package`, so a
  stale mount directory shadowed the very pin that field exists to protect. A quoted value now
  ends at its real closing quote in all three (a `#` inside it stays data, and `\"` is an escape,
  not the end of the string) and a bare value is cut at the first `#`, matching `tomllib`.
- **Model-routing init works without a mounted tree (C37).** `tools/model_routing/init.py`
  resolved its registry at `<AITNA_ROOT>/akmon/tools/model_routing/registry.json`, which does
  not exist in mount mode `package` — the attach step crashed there. It now resolves the
  standard tree the same way `bin/sync.py` does (the mount for mounted modes, its own tree
  otherwise, with the recorded `mount` field deciding so a stale mount directory cannot shadow
  a package-mode pin), and finds the project root through `<AITNA_ROOT>/.akmon.toml` as well as
  through the mount.
- **The version-skew notice stops firing on every command (C61).** In a mounted consumer the
  recorded pin is `git describe --tags` (`v0.3.0`) while the CLI's own version is PEP 440
  (`0.4.0.dev0`), so a raw string comparison never matched: the notice printed on every `akmon
  sync` / `akmon verify`, and rendered the pin as `vv0.3.0`. The comparison now normalizes the two
  recorded spellings — a leading `v`, and a `git describe` distance — before comparing; a tree
  that is *past* the tag the CLI matches gets its own distinct notice instead of a mismatch claim;
  and both notices print each version as it was recorded. A PEP 440 pre/post/dev segment is
  deliberately still a different version rather than another spelling of the same one.
- **The `TASKS.md` status check reads the status field (C65).** `verify.py` searched the whole
  entry line for `active|blocked|deferred|done`, which cannot fail on the defect it names: an
  entry whose *prose* contained "blocked" passed with any status text at all, and one whose prose
  contained "done" was reported as needing archiving. Both directions are fixed — the check now
  reads the third `·` field, an indented note under an entry is no longer held to the entry
  grammar, and both warnings name the offending ids instead of only counting them. A consumer
  whose `_aitna/TASKS.md` carries free-form statuses will see a new warning naming them; the
  accepted form is one of the four status words, optionally followed by a qualifier —
  `blocked (after C51)`.
- **Release check subject scoping (C9):** `--subject akmon` now runs upstream self-CI and meta tests from the akmon source root instead of running consumer-only `sync`/`verify` against the wrong layout.
- Package-mode hooks discover the project from nested working directories through
  `<AITNA_ROOT>/.akmon.toml`. C39 initially used `<AITNA_ROOT>/.akmon` as their runtime root and
  materialized the stdlib model-routing/D2 dependencies; C77 supersedes that carrier, running
  the hooks and their dependencies from the installed package instead.
- **The Codex advisory hooks now actually fire (C48 + C47).** `role-on-code`,
  `analysis-guard` and `d2-ledger-reminder` had produced no output in any Codex session since
  they were wired, for two independent reasons: `codex_adapter.file_paths` looked for the patch
  body under a `patch` key that the measured 0.146.0 payload does not send (it puts it in
  `tool_input.command`), and the planning-doc/code path predicates matched only absolute paths
  while patch bodies carry repo-relative ones. Both are fixed and verified against the payload
  captured from codex 0.146.0. An already project-trusted consumer whose affected hook entries
  are approved will start seeing these reminders where it previously saw none — no akmon
  configuration change is needed. Codex host trust remains separate: a fresh consumer must trust
  the project and approve its hooks, and any later `sync` change to an approved `.codex/hooks.json`
  entry invalidates the affected approval and requires review and re-approval through `/hooks`
  ([N7 evidence](https://github.com/akumidv/ai_akmon/blob/main/meta/reviews/n7-codex-hook-delivery.md)). New failure signal: when an edit
  matcher fires and no path can be read from the payload, the hook says so on stderr instead of
  staying silent, so the next vendor payload change is visible rather than inert. **Known 3.9
  gap:** the package declares `requires-python >=3.9`, but `hooks/codex-hook.py` evaluates a
  PEP 604 union (`HookResult | None`) at **import** time, which needs 3.10 — so on a 3.9 host
  every wired Codex entry (these three plus `session-start`) exits before any advisory runs. The
  paragraph above holds as written on 3.10+; a 3.9 consumer sees no Codex hooks at all until the
  floor is repaired or the declared floor is raised.
- **Codex malformed-edit diagnostic loudness (C36(c)/D2-21):** the defect signal is emitted
  once across the three handlers for each reliable session/tool-use pair, repeats for a later
  bad event, and repeats fail-visible when either identity is unavailable. Marker lifecycle
  remains open under C36(a), so this item is not an exactly-once-per-session guarantee.
- **Codex PreToolUse matcher now names routes, not spellings (C49).** The generated
  `.codex/hooks.json` matcher changes from `Edit|Write|apply_patch` to **`Bash|apply_patch`**:
  measured on codex 0.146.0, the first three are aliases for one patch call, while the shell
  matches as `Bash` and was named by nothing — so every mutation made through the shell
  (`apply_patch` heredoc, `sed -i`, redirection, `python3 -c`) was invisible to all wired
  hooks. Consumers re-run `sync` to pick the new matcher up — on Codex that re-sync is a
  matcher-only change to an already approved group, so it flips every `PreToolUse` entry in that
  group to `modified`, and those entries stay inert until re-approved through `/hooks`
  ([N7 evidence](https://github.com/akumidv/ai_akmon/blob/main/meta/reviews/n7-codex-hook-delivery.md)). A Bash command is classified as an
  edit only when a recognized `apply_patch` invocation carries a valid patch envelope; this
  path depends on the C47/C48 fixes above. Every other Bash call stays unclassified. The three
  separately launched path-keyed hooks share one atomic marker, so exactly the first process emits
  one combined stderr diagnostic per reliable session id that the route **may mutate files unseen**;
  it repeats if no id is available. Whether Codex shows that stderr to the owner is unverified.
  The exact heredoc route is now observable to advisories;
  the original hard-deny bypass remains open because these hooks are advisory and no matcher
  makes a denied effect unbypassable.
- **Overlay brief validation (C50):** per-agent `briefs` keys now match agent names
  case-insensitively and treat `-`/`_` as the same notation, so an unmigrated consumer overlay
  survives the `k-*` → `k_*` rename. An unknown, colliding, or malformed key is now a hard
  error: `init.py` writes nothing and exits 2, and the routing hook refuses a rebind. The
  deliberate cost is that generated agents and their model pin stay stale until the broken
  overlay is fixed, instead of being regenerated after silently dropping project instructions.

## v0.3.0

### Added
- **Model routing — capability tiers** ([MODEL.md](MODEL.md) §10, ADR 0004): task-kind →
  tier matrix and per-vendor semantic selection policy as data in
  [`tools/model_routing/registry.json`](tools/model_routing/registry.json) (project overlay:
  `<aitna-root>/model-routing.json`, deep-merged; may add per-agent `briefs`); the
  idempotent [`tools/model_routing/init.py`](tools/model_routing/init.py) computes the
  tier→model binding relative to the orchestrating model and generates the `k-*` subagent
  definitions (`.claude/agents/`, committed) plus `.claude/model-routing.local.json`
  (per-user — consumers gitignore it, with `.claude/model-routing.log`).
- **Two routing hooks**, wired by `sync.py` for Claude Code:
  [`hooks/model-routing.py`](hooks/model-routing.py) (SessionStart — binding status line /
  init instruction, weak-orchestrator warning) and
  [`hooks/delegation-log.py`](hooks/delegation-log.py) (PreToolUse `Task|Agent` — one TSV
  log line per delegation, zero token cost).
- **Tier floor guardrail** ([guardrails/_common.md](guardrails/_common.md) § Route by task
  kind) and one-line tier annotations in the triad roles and the review/code/design flows.
- **Delegation-nudge hook**: [`hooks/delegation-nudge.py`](hooks/delegation-nudge.py)
  (PreToolUse, combined matcher `Bash|Edit|Write|MultiEdit|Task|Agent`) counts consecutive
  orchestrator edit/shell calls since session start or the last subagent delegation and,
  past a threshold (default 10, env `KEYSTONE_DELEGATION_NUDGE_THRESHOLD`), injects an
  advisory reminder to route by task kind to the `k-*` delegates — once per drift episode;
  a subagent delegation resets the counter and re-arms the reminder. Never blocks. Wired by
  `sync.py`.
- **Statistics digest** (`stats-digest` skill + tool, the on-demand counterpart to the
  zero-token delegation log): [`tools/model_routing/stats.py`](tools/model_routing/stats.py)
  parses the delegation log and the current session transcript (orchestrator + per-subagent
  token usage), queries the Claude OAuth usage API for remaining session/week budget
  (degrades to `unavailable` offline), writes the full report to `.claude/stats/` and prints
  a compact digest; [`skills/stats-digest/SKILL.md`](skills/stats-digest/SKILL.md) drives it
  on the owner's chat trigger and gates learn-loop recommendations on owner confirmation.
  Known limit: the delegation log is append-only across sessions, so delegation counts span
  the log, while token stats are per-session.
- **Cross-vendor second-opinion runner**:
  [`tools/model_routing/second_opinion.py`](tools/model_routing/second_opinion.py) runs an
  advisory review at a verify/align gate through the registry-selected CLI. Claude-led sessions
  default to Codex (`codex exec`); Codex-led sessions default to Claude
  (`claude -p --output-format text`). The runner writes the full report under the configured
  per-vendor report directory and prints a digest; it is not a blocking hook.
- **Onboarding surface**: README rewritten as one coherent top-level document — why akmon
  exists (the failure modes it counters + the two-budget goal function), the three axes in
  brief, the "How a session runs" walkthrough (orchestrator + `k-*` smiths flow diagram,
  routing-is-data, hooks), an annotated repository map, the consumer lifecycle
  (attach → stay current → learn-loop give-back), and start-here pointers for consumers
  (BOOTSTRAP) vs akmon developers (meta/); [MODEL.md §11](MODEL.md#11-principles--the-shape-in-seven-lines)
  names the seven design principles (index lines linking each fact's owner);
  [`examples/gate-anatomy.md`](examples/gate-anatomy.md) walks a real gate end to end
  (yardstick → zone fan-out → synthesis → gate-pack → clean-context audit → validate-loop
  evidence), sourced from the 2026-07-05 self-audit.
- **Privilege-escalation guardrail** ([guardrails/_common.md](guardrails/_common.md) §
  Privilege escalation): `hooks/hook_core.py::privilege_escalation_guard_result` denies any
  Bash command containing `sudo` outright — no ask, unconditional — composed into the same
  PreToolUse entrypoint as the commit guard (`git-commit-guard.py`, and the Codex
  `git-commit-guard` hook mode). A permission boundary (a root-owned file, a denied write) is
  something the agent reports to the owner, never routes around.

### Changed
- **Guardrail posture in unattended sessions (C31/D2-11)**: a hook-forced `ask` was found to
  be a silent no-op in a Claude Code background/child session — no block, no prompt. The
  commit guard (`git-commit-guard.py`) and the delegation nudge's hard rung
  (`delegation-nudge.py`) now escalate any `ask` to a hard `deny` whenever the PreToolUse
  payload's `permission_mode` is not the interactive `default` (a missing field escalates
  too — treated as the worst case). Consumers may see a `deny` where they previously saw a
  silently-passed `ask` in `acceptEdits`/`plan`/`dontAsk`/`bypassPermissions` sessions or
  automation that omits `permission_mode`.

### Migration
- Re-run `bin/sync.py` (wires the two new hooks into `.claude/settings.json`), run
  `tools/model_routing/init.py`, and add `.claude/model-routing.local.json` +
  `.claude/model-routing.log` to the project `.gitignore`.
- To use Codex-led routing or Claude second-opinion review, keep the OpenAI and Anthropic
  selection-policy/second-opinion entries in `tools/model_routing/registry.json` or override
  them in the project overlay (`<aitna-root>/model-routing.json`). Concrete model aliases come
  from local discovery / `--available`, not from committed registry data.

### Fixed
- **README `develop/` links** (README.md:52,54) pointed at a directory that had been renamed
  to `meta/`; MODEL.md §10 restated the pre-ADR-0006 selection policy ("reasoner = highest")
  against the registry's dynamic `reasoner: "orchestrator"` — both now match the tree/registry.
- **`bin/verify.py` / `meta/self_ci.py` drift (C26)**: the same reasoner-policy drift as above
  had also reached the *checker code*, not just docs — `_check_model_routing_registry` asserted
  `reasoner == "highest"` only, false-erroring on the registry's own ADR 0005/0006 dynamic
  default (`"orchestrator"`); `self_ci.py`'s fixture copy-list separately omitted
  `second_opinion.py`. Both made every verify-touching CI leg deterministically red on a clean
  tree. Now accepts `reasoner` in `("orchestrator", "highest")`, copies `second_opinion.py` into
  the self-CI fixture, and a new test asserts the checker passes against the *live* registry
  (not just a fixture that happened to still say `"highest"`).
- **Codex hook output contract**: `hooks/codex-hook.py` now reads the Codex SessionStart `cwd`
  payload and `hooks/codex_adapter.py` serializes hook results as `hookSpecificOutput` JSON, so
  Codex CLI 0.142 accepts the generated SessionStart hook instead of reporting hook failure.

## v0.2.1

### Added
- **Integration record `<AITNA_ROOT>/.akmon.toml`** ([BOOTSTRAP.md](BOOTSTRAP.md) §C) — a
  machine-readable (TOML) record of the akmon version a project sits on, plus its pinned test
  env. The agent writes it on attach/realign (step 6); `verify.py` validates it; the bump procedure
  diffs it against this CHANGELOG to compute which `Breaking`/`migration` entries still need
  verifying. Read via `tomllib`, with a stdlib line-parser fallback for host Python < 3.11.
- **Version-windowed delta-check** in the bump procedure ([BOOTSTRAP.md](BOOTSTRAP.md) "Pull the
  latest shared layer") — `from` = recorded version, `to` = target; walk only the `Breaking`/
  `migration` lines in `(from, to]` as a checklist.
- **Optional `[test].runner`** in `.akmon.toml` ([BOOTSTRAP.md](BOOTSTRAP.md) §A5/§C) —
  attach pins the project's existing test env (its own manager, or a `_aitna/.venv` only when the
  project has no Python env) and `release_check` runs it verbatim instead of guessing. Absent →
  discovery fallback, so projects without the field are unaffected.

### Changed
- **`verify.py` validates `<AITNA_ROOT>/.akmon.toml`** on a consumer (where akmon is a
  mounted submodule); skipped when run against the akmon repo itself. A *missing* record is a
  non-gating note (does not fail `--strict`); only a *present but malformed* record (missing
  required keys) is an error. Adopting the record is optional — a realign writes it.

### Fixed
- `verify.py` now checks `roles/review.md` exists (it was added as a role but left out of the
  required-files list).
- `tools/release/release_check.py` test-runner resolution: it now prefers the dev-layer venv
  (`_aitna/.venv`), invoked as `<venv>/bin/python -m pytest` (not the `bin/pytest` console script,
  whose baked-in shebang breaks on a relocated venv); and when it falls back to `uv` it installs
  pytest on the fly (`uv run --with pytest`) — a bare `uv run pytest` ran in an ephemeral env
  without pytest and failed the release check on hosts with `uv` but no pytest on PATH.

## v0.2.0

### Added
- **`release` skill** ([`skills/release/SKILL.md`](skills/release/SKILL.md)) — the first akmon
  skill; the agent-facing how-to for the release role (frame → collect → classify → gate → verify →
  handoff), with the D5 stop boundary.
- **`tools/release/release_check.py`** — the first akmon `tools/` entry; a propose/prepare release
  tool (`--state` / `--check` / `--plan`), subject-parameterized `--subject {akmon,package}`
  (pin-bump deferred, T18). Runner-resilient verify (`uv` → `.venv` → system `pytest`); never
  commits/tags/pushes. Driven by the `release` skill (T14).
- **`tools/README.md`** — the akmon SHARED `tools/` index, with the `tools/` vs `bin/` boundary.
- **`meta/bin/validate.py`** — the dev-layer validator (counterpart to `bin/verify.py`): checks
  akmon's own tree, runs the synthetic-fixture self-CI, and runs the unit tests. A consumer
  never runs it; akmon runs it in-tree. (C7)
- **BOOTSTRAP dev-layer venv** — attach (§A step 5) now provisions a `_aitna/.venv` and installs
  the agent-tooling deps (pytest) **when the project language is not python/mixed**, so the
  akmon-dev validator and any future deps-bearing tool can run on a non-Python project. The
  venv lives outside the submodule, is gitignored (§D), and is never needed for the stdlib-only
  consumer CI checks. (C8)

### Changed
- **Sharper SessionStart role hint** — the active-agent reminder now carries the DEVELOP routing
  discriminator (decompose → review · construct → architect · realize → engineer) up front, when
  the project has dev agents, instead of a vague "pick the one the task calls for". The agent gets
  the picking rule at session start, not only after a code/planning edit. OPERATE-only projects
  keep the generic line. (A10 — renumbered A29)
- **Configurable dev-layer root** — `_aitna/` is now the *default*, not a hard-coded literal. A
  project may relocate the dev layer by declaring **`AITNA_ROOT`** (a project-root-relative path,
  e.g. `tools/ai`); akmon then mounts at `<AITNA_ROOT>/akmon` and `sync.py` / `verify.py` /
  the hooks derive every path (generated pointers, hook commands, the do-not-edit banner) from it.
  Unset → `_aitna`, byte-identical to before. Documented in MODEL.md §2 + BOOTSTRAP §A. (A4)
- `verify.py` gains `check_akmon_gitignore` — warns when the akmon submodule has no
  `.gitignore` ignoring `__pycache__/` (so a release commit cut from the submodule stays clean).
- **USE/dev verify split** — `bin/verify.py` is now the **USE-contract verifier only**: it
  dropped the akmon-self layout/CI requirements and no longer references the dev layer at all.
  akmon-self checks moved to the new `meta/bin/validate.py`. Consumer CI is unchanged
  (`sync.py --check` + `verify.py --strict`). (C7)
- **Stricter USE-surface isolation** — the develop-boundary check became
  `check_use_surface_isolation`: it now scans the *whole* USE surface (incl. `skills/`, `tools/`)
  and fails on **any mention** of the dev layer — numbered `ADR ####` / `ROADMAP O#` citations and
  dev-tree paths in links *or* inline code — not just markdown links. Generic vocabulary ("file an
  ADR") stays legal. (C7)
- **Terminology** — the third axis is now consistently called **Archetype** (was "Project type")
  across `MODEL.md`, `ARCHETYPES.md`, `BOOTSTRAP.md`, `README.md`.

### Breaking
- **Dev layer renamed `develop/` → `meta/`.** akmon's own development artifacts (CONCEPT,
  decisions/ADRs, ROADMAP, design, reviews, tests, self_ci) now live under
  `_aitna/akmon/meta/`. The rename avoids colliding with the **DEVELOP** role/mode of the
  model. *Migration:* a consumer that hardcoded any `_aitna/akmon/develop/...` path (CI, docs,
  scripts) must repoint it to `meta/...`. CI that ran `develop/self_ci.py` / `pytest develop/tests`
  should drop them (those are akmon-self checks, run via `meta/bin/validate.py`, not a consumer
  concern). (C7)

## v0.1.0

First tagged release of the akmon standard — the initial reviewed baseline consuming projects
pin to. Everything below is the contract a new consumer adopts on first mount; there is no prior
version to migrate from, so the `Breaking` note applies only to projects that mounted a pre-tag
akmon and still carry old-style skill frontmatter.

### Added
- **`release` role** + [release pipeline](pipelines/release.md): a subject-parameterized DEVELOP
  role (package / akmon tag / pin bump) with a two-mode cycle (lightweight cut · periodic
  cadence). Locked in [ADR 0001](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0001-release-and-roles-model.md).
- **`learn` role** ([learn](roles/learn.md)): the learn loop now has an owning role wrapping the
  `memory-distill` + `learning` pipelines.
- **`decisions/`** — akmon now keeps its own ADRs (this is where standard-level decisions land,
  parallel to a project's `docs/dev/decisions/`).
- **`CHANGELOG.md`** (this file) and the `v0.x.y` versioning convention.
- **Skill contract** — `SKILL.md` frontmatter now requires `name` / `description` / `when_to_use`
  / `owner`, checked by `verify.py`.

### Changed
- `verify.py` is stricter: validates the cross-agent pointer contract (vendor pointers import
  `AGENTS.md`; AGENTS.md stays hand-reviewed, not generated) and the skill contract above.
- `sync.py` now prunes orphaned banner-marked generated skill stubs; `verify.py` flags them.
- CI runs the akmon self-CI fixture (`bin/self_ci.py`) alongside sync/verify/pytest.

### Breaking
- **Skill frontmatter** — consuming projects with existing `skills/*/SKILL.md` must add the
  `when_to_use` and `owner` fields (and ensure `name` matches the skill directory), or
  `verify.py --strict` will fail. Migration: add the two fields to each skill's frontmatter.
