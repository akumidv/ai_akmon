# Profile: Rust (language)

The **language** profile for Rust — `akmon init` imports it from `AGENTS.md` for a project with a
`Cargo.toml` or a declared Rust language, so it loads at session start. It layers on the
[common guardrails](../guardrails/_common.md) and the [code rules](../rules/code.md), which state the
principles for any language; this file says how they read in Rust, and only what no checker can see.

> **Checked rules live in the manifest's lint tables, whose starting values are
> [`rust-lints.toml`](rust-lints.toml)** (rustc and clippy levels, each annotated). Cargo cannot
> extend a file, so a project copies those tables into its `Cargo.toml` — or into
> `[workspace.lints]` of a workspace root — and adjusts them there, never in akmon's file.
> **The project's own rules win:** where its manifest switches a lint off or decides otherwise,
> follow the project, not this file.

## Toolchain — the project's own

- **Cargo is the one build tool, and `Cargo.lock` is committed** (library crates included), so a
  build is reproducible.
- **`rust-version` (the MSRV) is declared** in the manifest, and the code builds on it: no language
  feature and no standard-library API newer than it. CI builds on the MSRV as well as on stable.
- **`rustfmt` formats;** the project's own `rustfmt.toml` wins, and no one formats by hand.
- **`cargo clippy --all-targets -- -D warnings` is clean.** Lint levels live in the manifest's
  `[lints]` table; a workspace declares `[workspace.lints]` once and each member inherits it with
  `lints.workspace = true`. A suppression is an `#[expect(lint, reason = "...")]` on the one item,
  never a crate-wide `#![allow]`.
- **`akmon check` runs the project's checks** as declared under `[check]` — `cargo fmt --check`,
  clippy, whatever it runs — and the pre-commit step calls it.
- **Tests:** the project's runner, pinned as `[test].runner` in `<dev root>/.akmon.toml`
  (`cargo test`, or `cargo nextest run` where the project uses it).

## Design — the common principles, read in Rust

- **Data or behaviour.** Data is a `struct` or `enum` with derives and no hidden behaviour;
  behaviour is an `impl` that owns its state. Input is parsed into a type at the boundary
  (`serde` or a hand-written parser) and the code inside trusts that type.
- **A contract carries a type,** not a map: a newtype over a bare `String` or `u64`
  (`struct AccountId(u64)`) says what the value is and keeps two ids from being swapped.
- **Failure is a `Result`.** A library defines its error enum (`thiserror` or by hand) and keeps the
  source error as the cause; a binary may use `anyhow` at its edge. No `unwrap` or `expect` in
  library code except on an invariant, and then the message states the invariant. `panic!` is not a
  failure signal: it marks a bug.
- **Borrow before clone.** Take `&str`, `&[T]`, `&Path` or `impl AsRef<_>` and return owned values;
  a `.clone()` that only silences the borrow checker is a design question, not a fix.
- **`#[non_exhaustive]`** on a public enum or struct that will grow, so a new variant or field is
  not a breaking change.
- **The `pub` surface is minimal** — `pub(crate)` is the default for what leaves a module — and
  every public item carries a `///` comment, with a runnable doc example where it helps.
- **No mutable global state.** No `static mut`; a module-level value is a `const`, or a `static`
  initialized once through `OnceLock` and read-only afterwards.
- **Concurrency stays at the edges.** Hand data between threads through channels; keep an
  `Arc<Mutex<_>>` small and its lock scope short; state `Send` and `Sync` bounds in the signature
  that needs them instead of discovering them at the call site.
- **A resource is released by `Drop`** (RAII): a guard or a handle, never a `close()` the caller
  must remember.
- **A function that has grown past a screen is split,** or says why it is not.
- **Every callable reads as `f(subject, *rest)`** ([code rules](../rules/code.md)): in an `impl` the
  subject is `self`, and a free function takes the data it acts on first.
- **Imports are real and current.** Verify a crate, a feature and an item exist at the version the
  manifest pins before using them ([_common.md](../guardrails/_common.md) § Verify against reality).
- **Reuse the project's abstractions** — its traits, error types and shared crates: extend them,
  don't fork them.

## `unsafe`

- **Only where safe code cannot do the job,** in the smallest block, inside a module that wraps it in
  a safe API: the rest of the crate never sees `unsafe`.
- **Every `unsafe` block carries a `// SAFETY:` comment** stating the invariant that makes it sound
  and why the surrounding code upholds it; an `unsafe fn` or `unsafe trait` states its contract in a
  `# Safety` section of its `///` comment.
- **`#![deny(unsafe_op_in_unsafe_fn)]`**, and clippy's `undocumented_unsafe_blocks` — both set in
  [`rust-lints.toml`](rust-lints.toml) — make the first two rules a check where one can see them.
- **The safe/unsafe boundary is tested under Miri** (see the table below).

## Tests

- **A behaviour change ships with a test.** Unit tests sit in a `#[cfg(test)] mod tests` beside the
  code they test; integration tests are files in `tests/` and use the crate as a consumer does.
- **Doc tests run** with the rest: an example on a public item is a test, and it stays compiling.
- **No real network or secrets in unit tests.** Use fixtures and fakes; an integration test that
  needs credentials reads them from `.env` and is opt-in.
- **Mark slow and networked tests `#[ignore = "reason"]`** so the default run stays fast and
  hermetic, and run them on request (`cargo test -- --ignored`).
- **Tests pass before a commit** (the [pre-commit](../pipelines/pre-commit.md) gate).

## Verification kinds — the tools in Rust

A specification states the criterion of each verification kind: the bar, the tool and the result.
This profile only names the Rust tool for each kind.

| Kind | Rust tool | How it reads |
|---|---|---|
| `perf` — time, cycles, allocations, stack | `criterion` for time, `iai-callgrind` for instruction counts, `dhat` for allocations | a benchmark per stated bar; the specification names the budget, the tool reports the measure |
| `proof` — a property holds for every input in a bound | Kani | a `#[kani::proof]` harness, with its unwind bound stated beside it |
| `ub` — no undefined behaviour | Miri (`cargo +nightly miri test`) | run over the tests that cross the `unsafe` boundary |
| `fault` — behaviour when a dependency fails | failpoints (the `fail` crate behind a cargo feature) | integration tests drive each failpoint and assert the outcome |
| `mutation` — the tests detect a changed behaviour | `cargo-mutants` | surviving mutants are listed: zero, or each one justified |
| property — a rule over generated inputs | `proptest` | a weaker step than `proof`: it samples, it does not cover |

## Packaging

- **The public API is explicit:** what the crate exports from `lib.rs` is the documented surface;
  everything else is private or `pub(crate)`.
- **Optional dependencies are cargo features,** not core dependencies: the manifest declares each
  feature, the documentation says what it enables, and a test or a command that needs one says so.
