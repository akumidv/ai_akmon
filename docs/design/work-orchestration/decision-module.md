# B4 — The decision module: a separable module, and akmon as its first host

> Block of the [work-orchestration track](README.md) · ergon **A88** · specification
> [decision-module.spec.md](decision-module.spec.md) · decisions: [ADR 0034](../../adr/0034-work-orchestration.md)
> D02 (the decision point), D04 (the levels of the material), D05 (the bundle), D10 (several deciders, the
> rule always holds), D11 (the review cycle and its policy), D13 (a separable module with its own contract).
> Tuning the real points is ergon [A84](README.md#the-blocks). Decisions recorded at the artifact where they are
> made, supervision, the retrospective and replay on finished work: [decision-traces](decision-traces.md).
>
> This file describes the **target**: the module as it stands once it lives in its own repository. §8 says
> how it is built inside akmon so that the move is a copy, not a rewrite. When the module's folder exists,
> this design and its specification move into it (§8.2).

## 1. The problem

A system that asks the same small question many times — which route serves a work item, is this review
finding real, does this numeric hypothesis hold on new data — answers it today by a person, by a prompt
written once, or by code that never learns. The owner asked for one module that:

- answers such questions **universally**, for any host: akmon's orchestration first, and later a
  market-analysis project that tests numeric hypotheses and plugs a verifier into the module;
- **knows its own models** — several of each kind, behind adapters: rules, nearest-neighbour indices,
  probabilistic and mathematical models, neural networks trained for one problem, general LLMs through
  harnesses, decision models behind APIs, external models local or remote;
- keeps the **material** each answer is learnt from in folders the host configures, and learns from it only
  in a cycle the developer controls;
- has a **standard request and response**, so a host in any language talks to it the same way;
- can be **taken out** of akmon into its own repository and developed on its own.

The module keeps material, not decisions: what an owner decided stays in that owner's records.

## 2. Current truth — the delta base

| Fact | Owner today | Where |
|---|---|---|
| a decision point, several deciders, the journal, the review cycle, four levels of material | ADR 0034 D02, D04, D10, D11 | this design, §3–§6 |
| a measured score per (model, scaffold, role family) | ADR 0030/D01, D03 | `tools/model_profile/` — measurement stays there; the module reads no ledger of its own |
| one launch layer starts another harness and model | ADR 0034/D09 | B1 — the module's LLM adapter calls it through the host |
| evaluation and outcome rows, joined by `call_id` | ADR 0034/D08 | B1 §3.4 |
| nothing of the module is built | — | — |

## 3. What the module is

```
                host (akmon, a market-analysis project, …)
                  │ ask (JSON)                 ▲ answer (JSON)        outcome (JSON) ─┐
                  ▼                            │                                     │
  ┌──────────────────────────────── decision module ─────────────────────────────────┼──┐
  │ points ── a point: question, answer type, rule, deciders, policy, scope          │  │
  │ engine ── champion answers; challengers in shadow by budget; rule always holds   │  │
  │ registry ── models by id, each behind one adapter kind                            │  │
  │ journal ── one row per ask, the state's hash, every decider's answer  ◄──────────┘  │
  │ review ── accumulate → review → apply by policy; parameters versions; rollback       │
  │ stores ── doxa (local) · episteme by scope · models · shipped points ← paths from config
  └──────────────────────────────────────────────────────────────────────────────────────┘
                  ▲ verifier (an external labeller: a gate, an owner, a backtest)
```

Five parts, each with one job: **points** say what is asked; the **registry** says which models exist and
how each is reached; the **engine** answers an ask; the **journal** keeps what was asked and answered;
the **review** turns labelled material into new parameters. The **stores** are folders the host names: `doxa`, `episteme` by scope, `models`.

## 4. The contract — request, response, outcome

Every message is one JSON object with a `schema` field naming its kind in two words — whose it is and what it is
(`metis.ask`); a reader refuses a kind it does not know. A kind changes by addition only: a reader ignores a
field it does not know, a field whose meaning changes takes a new name, and a change no reader could follow is a
new kind. JSON Schemas ship with the module (`schemas/`), and both the CLI and the library API validate against
them at the boundary.

### 4.1 Ask

```json
{
  "schema": "metis.ask",
  "ask_id": "a-7f3c2e",
  "point": "review.finding_real",
  "case": {
    "text": "The loop reads the file twice when the cache is cold …",
    "features": {"severity": 3, "lines_touched": 12},
    "facts": {"gate": "pre-commit", "reviewer": "codex:sol"}
  },
  "budget": {"calls": 2, "tokens": 20000},
  "want": {"explain": true}
}
```

- `ask_id` is the host's; it is the join key for the outcome. Absent, the module makes one and returns it.
- `case` is what the deciders see: `text` for the lexical, embedding and LLM deciders, `features` (numbers)
  for linear, probabilistic, neural and mathematical models, `facts` (flat strings) for rules. A point
  declares which of the three it reads; the others are ignored, not refused.
- `budget` caps the remote challengers of this ask; the session's budget is the host's config (§5).
- `artifact` (optional) is the host's pointer to where the case and its result can be found later — a commit, a
  session and its turn, a pull request, a backtest's data window. The journal keeps it (a pointer, not the
  case), so a labeller can find the outcome when the caller never sends one (§7.1).

### 4.2 Answer

```json
{
  "schema": "metis.answer",
  "ask_id": "a-7f3c2e",
  "point": "review.finding_real",
  "answer": "yes",
  "confidence": 0.82,
  "answered_by": {"decider": "knn-lexical", "model": "knn-lexical:default", "params": "v4"},
  "rule_answer": "no",
  "deciders": [
    {"decider": "rule", "answer": "no", "status": "ok"},
    {"decider": "knn-lexical", "answer": "yes", "confidence": 0.82, "status": "ok", "cost": {"ms": 1}},
    {"decider": "llm", "model": "codex:sol", "status": "skipped", "reason": "over budget"}
  ],
  "explain": "4 of 5 nearest labelled cases are real defects (k=5)"
}
```

- `answer` has the point's **answer type** (§6.1): one of a closed set, a yes/no, a number with an interval,
  a probability, or a ranking.
- `answered_by` names the decider, the model and the parameters version that produced it; `rule_answer` is always
  there, so a host can see when the champion overrode the rule.
- `deciders` lists every decider that ran or was skipped, with its status — `ok`, `deferred` (failed this
  ask), `skipped` (budget, sampling, circuit open) — so a score is never built on a hidden sample.

### 4.3 Outcome

```json
{"schema": "metis.outcome", "ask_id": "a-7f3c2e", "label": "yes", "source": "gate"}
```

`source` is who labelled it: `owner`, `gate`, `verifier` (an external check the host trusts — a test run,
a backtest, a statistical test), or `delegate` (evidence, never a promoter). A numeric point's outcome
carries the observed `value`; the review scores the answer against it. An optional `labeller` names the
program or session that found a late label (§7.1).

### 4.4 Errors

A refused message is answered with `{"schema": "metis.error", "ask_id", "error": "<condition and value>"}`
and a non-zero exit at the CLI; the library raises. A decider's failure is **not** an error: the rule
answers and the decider is listed as `deferred`.

## 5. Configuration — how a host installs it

The host passes **one configuration file**; the module reads nothing else of its own accord (no environment
lookups deep in the code, no home-directory guess). Secrets are named by the environment variable that holds
them, never written in the file.

```toml
schema = "metis.config"

[stores]
doxa    = "meta/.local/metis/doxa"        # opinion not yet proven: journal, outcomes, caches, proposals — never shared
models  = "meta/.local/metis/models"      # model artifacts: indices, weights, trained networks — local
shipped = "<the host's shipped points>"   # read-only

[stores.episteme]                         # proven knowledge: accepted parameters versions and cases, by scope
project = "meta/metis/episteme"           # committed
user    = "~/.local/share/akmon/metis/episteme"   # carried across this host's projects

[budget]                                  # per session, for remote challengers
calls = 40
tokens = 400000

[points]
files = ["meta/metis/points.toml"]        # added to the shipped and user points

[models."knn-lexical:default"]
kind = "knn-lexical"

[models."embed:local-small"]
kind = "embedding"
adapter = "process"
command = ["python3", "-m", "embedder", "--model", "small"]

[models."llm:codex-sol"]
kind = "llm"
adapter = "launcher"                       # the host's launch layer; akmon: ADR 0034/D09
target = "codex:sol"

[models."decider:flash"]
kind = "decision-model"
adapter = "http"
url = "https://decider.example/v1/decide"
api_key_env = "DECIDER_API_KEY"
timeout_s = 8

[models."hyp:garch-1-1"]
kind = "math"
adapter = "process"
command = ["python3", "models/garch.py"]
```

- **The stores** are roles, not paths, and **every host keeps its own** (D-DM-USERPATH (a)): the module has no
  default path and no home of its own; akmon's mapping is ADR 0034/D04, a market-analysis project picks its own.
- **`doxa` is written on every ask; `episteme` only by the review cycle** (§7) — the passage from opinion to
  knowledge (ADR 0008, the metis amendment). Labelled cases the review accepted are a kNN's parameters, so they
  sit in `episteme`, beside the parameters versions.
- **`models` is local machinery** (D-DM-LAYOUT (a)): a parameters version names each artifact it uses by its hash,
  so an artifact missing on another checkout is rebuilt or fetched, never silently replaced; heavy binaries stay
  out of git.
- **A path is relative to the configuration file's folder**; `~` is the user's home, expanded once at load.
- **The models** are the registry (§6.2). A point names the model ids it may use; an id the registry lacks is
  refused at load, not at the first ask.

## 6. Points and models

### 6.1 A point

```toml
[point."review.finding_real"]
question = "Is this review finding a real defect?"
answer   = {type = "choice", values = ["yes", "no"]}
reads    = ["text", "facts"]
rule     = {kind = "threshold", fact = "severity", at_least = 3, then = "yes", else = "no"}
deciders = ["knn-lexical:default", "embed-knn:local-small", "llm:codex-sol", "decider:flash"]
champion = "rule"
policy   = "auto"            # auto · propose
stakes   = "high"            # low · high — decides how an automatic change is verified (§7)
scope    = "project"         # where its parameters go: project · user
sampling = {local = 1.0, remote = 0.1}
```

**Answer types:** `choice` (one of a closed set), `binary`, `number` (an estimate with an interval),
`probability`, `ranking` (an order of given items). A decider declares which types it can answer; a point is
refused at load when a named decider cannot answer its type.

**The rule** is data, not code: a small closed set of rule kinds (`threshold`, `match`, `table`, `constant`,
`order`) the module interprets. A rule no kind expresses is written as a model of kind `math` behind the
process adapter — the module never imports host code.

### 6.2 The registry — the module knows its models

| Kind | What it is | Learns in review | Built in |
|---|---|---|---|
| `rule` | the point's own rule | no | yes, standard library |
| `knn-lexical` | nearest labelled cases by BM25 | `k`, threshold | yes, standard library |
| `knn-embedding` | nearest labelled cases by cosine over vectors from an `embedding` model | `k`, threshold | yes; the vectors come from the embedding model |
| `embedding` | a text → vector model (local or API) | no | via an adapter |
| `linear` | logistic or linear regression over features or vectors | weights, bias, calibration | yes, standard library |
| `probabilistic` | a Bayesian or frequency model (Beta-binomial, naive Bayes) | its posteriors | yes, standard library |
| `neural` | a network trained for one problem, loaded from the models store | its weights, retrained outside or in review | via an adapter (an optional extra) |
| `math` | a closed-form or statistical model (a pricing formula, a GARCH fit, a test statistic) | its parameters, if it exposes a fit | via an adapter |
| `llm` | a general model asked the point's question with its criteria | the prompt version | via the `launcher` adapter |
| `decision-model` | a model trained to answer closed questions, behind an API | its threshold | via the `http` adapter |
| `external` | anything else that speaks the contract | its own | via `process` or `http` |

**Adapters** are a closed set, so no host code is imported by name:

| Adapter | Reaches | Contract |
|---|---|---|
| `builtin` | the standard-library deciders | in process |
| `process` | a local command — any language, any model | one `metis.ask` on stdin, one `metis.answer` on stdout, a timeout |
| `http` | a local or remote service | the same two objects over HTTP POST; the key from `api_key_env` |
| `launcher` | an LLM through a harness | the host's launch layer is given a prompt built from the point and the case, and returns text the adapter parses into the answer type |
| `library` | a Python object the host passes in when it embeds the module | an explicit `Engine(config, adapters={id: object})` — still no import by name |

**Availability is per call.** A remote model that times out is a deferral for that ask; a circuit-breaker
pauses it after consecutive failures and tries again after its pause; a first failure never marks it down for
the run.

### 6.3 The engine

The champion answers every ask; the rule is the champion until something beats it. Challengers run in shadow:
the local ones on every ask, the remote ones at the point's sampling rate and within the ask's and the
session's budget. A down, unconfigured or silent decider leaves the point where its rule puts it.

### 6.4 The journal

One JSON line per ask in the `doxa` store: `ask_id · point · state_hash · each decider's answer and status · the
answer used · the champion · the parameters version`. The case itself is never stored — its hash is the join key
to a labelled case kept by the host or in the `doxa` store's case file when the point's scope allows it. Outcome
lines join by `ask_id`.

## 7. The review cycle — how it learns

Learning is a cycle the developer controls: **accumulate → review → apply**.

1. **Accumulate.** Asks and outcomes append; nothing is retrained. An outcome may come at any time after its
   ask — a gate an hour later, a backtest a month later — and joins it by `ask_id`. An ask that never gets an
   outcome teaches nothing: it stays in the journal unlabelled and counts only for coverage, cost and
   availability, never for accuracy or promotion.
2. **Review** — `metis review [<point>]`: join the journal with its outcomes; keep only externally labelled
   outcomes (`owner`, `gate`, `verifier`) for promotion; split a holdout; fit the learnable models; score every
   decider on the holdout — accuracy or error for numbers, calibration (Brier), coverage, cost, availability — and
   test each change against the champion (§7.2).
3. **Apply, by the point's policy.**
   - `auto` — a challenger the test of §7.2 finds better than the champion is **verified** before it applies: the **holdout gate always**, and for a point with `stakes = "high"` also a
     **second opinion from another model family** on the change and its numbers (D-ORCH-AUTO-VERIFY (c),
     ADR 0034/D11). Applied, it leaves one short notice: *point, old → new, the numbers*.
   - `propose` — the default and the only policy of a hand-written point: a proposal with an id is written; the
     developer accepts it by id.
4. **Remind.** A host asks `metis status`; a point whose material has grown past its threshold with an
   undecided proposal yields one line. akmon prints it at session start, once.

Every applied change is a new **parameters version** in the store its scope names; the previous one is kept,
and `metis rollback <point>` restores it.

**A verifier** is how a host turns its own checks into labels: a gate's verdict, a test run, a backtest of a
numeric hypothesis on data the answer did not see. It writes `metis.outcome` lines with `source = "verifier"`;
the host decides which verifiers it trusts, in its configuration.

### 7.1 The labeller — outcomes the caller never sent

A caller often answers its own question and moves on without sending the outcome. Those asks are not lost: the
module lists them, and something outside it finds their outcomes later.

- **`metis pending [<point>]`** prints one `metis.pending` line per unlabelled ask: `ask_id`, `point`, `artifact`,
  the answer used and the state hash.
- **A labeller** is any program or session outside the module — a utility, a scheduled script, an agent session —
  that reads the pending list, looks each ask up through its `artifact` (a gate's log, the git history, a backtest
  on data the answer did not see) and writes `metis.outcome` lines with its `source` and its `labeller` name.
  The module never searches by itself: it does not know where a host keeps its results.
- **A label counts by its source.** A deterministic check the configuration trusts writes `verifier` and can
  promote; an agent session that infers a label writes `delegate` — evidence in the review report, never a
  promoter (§7, R9.1) — until the owner confirms it as `owner`.
- **Late and repeated outcomes.** An outcome joins its ask whenever it comes. A second one for the same ask from
  a stronger source replaces the weaker (`owner` > `verifier` > `gate` > `delegate`); two trusted sources that
  disagree mark the ask *disputed*, and the review leaves it out and lists it.
- An ask with neither a `artifact` nor a stored case can be labelled only by its caller.

The host writes its own labellers: akmon's label `review.finding_real` from whether a later commit changed the
flagged lines, and `route.target` from the launch's evaluation row (A88.4, tuned in A84).

### 7.2 The test — when a change beats the champion

A change is judged on the paired answers of the champion and the change on the same holdout cases — the temporal
holdout of [decision-traces](decision-traces.md) §10, one case per artifact and point. Two versions that answer
alike on every case propose nothing. The test replaces a margin and a minimum count; cost and availability are
still scored beside it (step 2), and the report gives them with the test.

- **A refit of the champion is a challenger** (D-DM-REFIT-TEST (a)). A new parameters version of the same decider
  — a rebuilt index, refitted weights, updated posteriors — takes the same test against the version it would
  replace, under `auto` and `propose` alike; it is never kept on its holdout score alone. An applied version stands
  until the next review; nothing applied is tested again after the fact.

- **A closed point — a challenger against the champion: the exact McNemar test** (D-DM-PROMOTE-TEST (a)). `b` is
  the count of cases only the challenger answered right, `c` of those only the champion did; the two-sided binomial
  test of `b` among `b + c` at one half. The challenger is better when `b > c` and `p < 0.05`. Several challengers
  in one review are corrected by Holm's method over their p-values. The fewest cases that can pass are six, all for
  the challenger (`p = 0.031`); at ten, nine to one passes and eight to two does not (`p = 0.11`). This is how two
  classifiers are compared on shared data ([Dietterich, 1998](https://doi.org/10.1162/089976698300017197)).
- **A numeric point — a paired bootstrap of the error** (D-DM-NUMERIC-TEST (a)). The cases are resampled with
  replacement, and each resample gives the mean of `|challenger − observed| − |champion − observed|`; the
  challenger is better when the 95% interval of that mean lies below zero. The seed and the count of resamples are
  in the report, so the interval reproduces.
- **A threshold of the same decider — always a proposal, even on an `auto` point** (D-DM-THRESHOLD-TEST (a)).
  Only the cases between the two thresholds change their answer. The proposal gives precision and recall at the
  old and the new threshold, each change with its 95% paired bootstrap interval, and the developer chooses: which
  of the two matters more is a judgement about the point, not a statistic. The proposal closes with one line naming
  the alternative the developer may take instead: the point declares the measure it favours and a floor for the
  other, and `auto` then applies a threshold whose interval for that measure lies above zero while the other stays
  above its floor (A84).
- **Calibration guards an automatic change** (D-DM-CALIBRATION-GUARD (a)). For a decider that gives a probability,
  the report gives the paired bootstrap of the Brier score difference, challenger minus champion, with its 95%
  interval. When the whole interval lies above zero — the challenger's probabilities are worse — `auto` does not
  apply the change and writes a proposal instead, naming the calibration. The guard never makes a challenger
  better: the test above alone does.
- **When an `auto` point is tested.** Only when its material has passed its threshold (step 4): a holdout tested
  again at every review until it passes would in time pass by chance.

## 8. Built inside akmon, separable from the first line

### 8.1 Where it lives

A top-level folder of the akmon repository, beside `tools/` and `src/`, with everything a repository of its own
would have:

```
metis/                        # the module's name (D-DM-NAME (a), ADR 0008)
  README.md                    # what it is, the contract, how to install it
  pyproject.toml               # the Python package; its core needs only the standard library;
                               #   adapters with heavy dependencies are extras
  package.json                 # the node package; its core needs only node's built-in modules
  schemas/                     # ask, answer, outcome, error, config, point — JSON Schema, shared by both
  src/metis/                   # Python: engine, registry, adapters, journal, review, stores, cli
  js/                          # node: the same parts, the twin (§8.3)
  tests/                       # the Python suite, runnable alone; js/*.test.mjs the node suite
  conformance/                 # the one behavioural spec: scenarios both command lines must pass
  docs/design.md, docs/spec.md # this design and its specification, moved here (§8.2)
  docs/decisions.md            # its own decision log, when it leaves
```

### 8.2 The separation rules

- **One-way dependency.** Neither implementation imports anything from akmon; a test fails if one does. akmon
  reaches it only through its public API or its CLI.
- **The host's things come in through configuration** — the store paths, the launcher, the verifiers. Nothing in
  the module names akmon, `.ergon`, or a harness.
- **Its documents live in its folder** once the folder exists: this design and its specification move to
  `metis/docs/` in A88.1's first step, and akmon's track README links there (D-DM-HOME (a), an exception to
  ADR 0023's layout recorded in ADR 0034/D13). akmon's own record keeps only how akmon
  uses it — ADR 0034's blocks on points, levels and the review cycle are restated in the module's decision log
  when it leaves, and ADR 0034 then points to that log.
- **Leaving is a copy.** `git subtree split --prefix=metis` yields its history; akmon then depends on it as a
  package.

### 8.3 akmon as a host

akmon's side is a thin **host adapter** under `tools/metis_host/`: it writes the module's configuration from
akmon's levels (ADR 0034/D04), gives the `launcher` adapter B1's launch layer, feeds outcomes from gates and
from the owner's answers, and prints the reminder at session start.

**Two implementations, Python and node** (D-DM-TWIN (b)) — the rule akmon itself follows
([ADR 0020](../../adr/0020-node-consumers-js-implementation.md) D01, D02, D06): a project that runs akmon from npm has
no Python, and the module must answer and learn there too. So:

- **One contract, one behavioural spec.** Both read the same schemas and pass the same `conformance/` scenarios
  through their command lines; a divergence the runtime forces is recorded beside the scenarios, as akmon's own
  `DIVERGENCES.md` does.
- **One material.** Both read and write the same stores in the same formats — journal, outcomes, parameters
  versions, caches — so a project can switch implementation, or run both, without losing what was learnt.
- **The built-in kinds exist in both** (rule, lexical kNN, linear, probabilistic, mathematical, the review cycle);
  their cores need nothing beyond the standard library or node's built-in modules.
- **Models with their own runtime are language-neutral.** An embedding model, a trained network, an LLM, a
  decision model behind an API are reached through the `process`, `http` or `launcher` adapter, the same in both;
  only the `library` adapter is per language.
- **Each athlos lands both implementations together**, with its conformance scenarios, as akmon's tools do.

akmon's Python side uses the Python package and its node side the node package. Where neither is installed,
**every point answers with its rule** (D10). akmon's own points (§9) ship
as data in the host adapter, not in the module.

## 9. akmon's first points

| Point | Question | Answer type | Rule |
|---|---|---|---|
| `route.dispatch` | which declared dispatch serves this work item | choice (eligible ids) | the declared order (B1 §3.2) |
| `route.target` | subagent, headless carrier, live session, developer-started session | choice | the style's table (B1 §3.3) |
| `second_opinion.worth_it` | is a second opinion worth its cost at this gate | binary | the gate's own policy |
| `review.finding_real` | is this review finding a real defect | binary | severity ≥ the gate's floor |
| `finding.route` | where does a report's out-of-scope item go | choice: later stage, separate task, rejected | match against the accept-when (B2 report) |
| `tests.pins_contract` | does a new test pin a new branch or contract | binary | the coverage difference |
| `tests.private_reach` | does a test assert a public contract or a private helper | choice | the allow-private marker and an import check |

A second host — a market-analysis project — would declare points like `hypothesis.holds` (`probability`, a
`math` champion, a backtest verifier) and `signal.size` (`number`); nothing in the module changes for it.

## 10. Grounds for the load-bearing choices

**A separable module with a JSON contract.** The owner may build it apart, and a second host is already in sight;
a module that imports its host cannot leave it. *Rejected:* a package inside `tools/` — it would grow akmon's
imports and akmon's layout into it.

**A closed set of adapters, no import by name.** Any model in any language is reached through `process` or `http`;
a Python object only when the host passes it explicitly. *Rejected:* plugin loading by a `module:function`
string — the code rules forbid import tricks, and it ties the module to the host's environment.

**Rules as data.** A rule is the point's floor and must hold where nothing else runs, including a bare interpreter.
*Rejected:* rules as host callbacks.

**A test instead of a margin.** A margin and a minimum count were two numbers nobody could ground, and on tens of
labelled cases a margin lets a chance win through. The exact McNemar test sets its own minimum from the counts.
*Rejected:* a margin on top of the test — on small holdouts it adds nothing and is one more number to tune; the
Wilcoxon signed-rank test for a numeric point — a second procedure, and it compares the median error rather than
the mean; a threshold applied automatically by a declared measure — the choice between precision and recall stays
the developer's until A84 has the material; the proposal names that option every time. A refit takes the same test
as any challenger: on tens of cases its gain is as likely noise. *Rejected:* keeping a refit on its holdout score
alone. Calibration guards and does not decide: *rejected:* the Brier test as a second condition to win — two tests
make a real gain harder to show and keep new models in shadow longer; Brier in the report only — a worse
calibration would apply under `auto` unseen, while `stakes` and the closeness to the threshold read the
probabilities; DeLong's test of AUROC — it compares the ranking over every threshold, while a closed point answers
at one, whose change is already a proposal, and a rule or an LLM decider gives no score to rank.

**Several deciders, ordered by cost, the rule always present; learning in a reviewed cycle; raw material local,
parameters upward; the journal stores a hash** — unchanged from ADR 0034 D04, D10, D11.

## 11. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-A83-DECIDERS** | (b) every decider kind, the kNN deciders built first | ADR 0034/D10 |
| **D-A83-LEARN** | (b) a policy per point; a cycle, not a step | ADR 0034/D11 |
| **D-ORCH-STORE** | (a) the levels — raw material local, parameters upward by scope | ADR 0034/D04 |
| **D-ORCH-AUTO-VERIFY** | (c) the holdout gate always, a second opinion from another model family for high stakes | ADR 0034/D11 |
| the module is separable, with a standard request and response, configured stores and its own registry of models | the owner's direction | ADR 0034/D13 |
| **D-DM-HOME** | (a) its design, specification and decision log move to its own folder when the folder appears — an exception to ADR 0023's layout | ADR 0034/D13, §8.2 |
| **D-DM-TWIN** | (b) two implementations, Python and node, one contract and one conformance corpus — first answered (a), reversed: akmon from npm has no Python (ADR 0020/D02) | ADR 0034/D13, §8.3 |
| **D-DM-NAME** | (a) the module is named `metis`; its levels `doxa` and `episteme` (D-DM-LEVELS (b)) | ADR 0008, amendment "the reservoir gains metis (A88)" |
| **D-DM-LAYOUT** | (a) `doxa` and `models` local, `points.toml` and `episteme` committed; accepted cases in `episteme` | ADR 0034/D04, §5 |
| **D-DM-USERPATH** | (a) every host keeps its own stores; akmon's user level is `~/.local/share/akmon/metis/episteme/` | ADR 0034/D04, §5 |
| **D-DM-PROMOTE-TEST** | (a) the exact McNemar test, `p < 0.05`, one case per artifact, Holm's correction over several challengers; no margin, no minimum count | §7.2; ADR 0034 block pending (§12) |
| **D-DM-NUMERIC-TEST** | (a) a paired bootstrap of the error, the 95% interval below zero, the seed in the report | §7.2; ADR 0034 block pending (§12) |
| **D-DM-REFIT-TEST** | (a) a new parameters version of the champion is a challenger and takes the same test, under `auto` and `propose` | §7.2; ADR 0034 block pending (§12) |
| **D-DM-CALIBRATION-GUARD** | (a) a paired bootstrap of the Brier difference; an interval wholly above zero turns an `auto` change into a proposal | §7.2; ADR 0034 block pending (§12) |
| **D-DM-THRESHOLD-TEST** | (a) a threshold change is always a proposal with precision and recall and their intervals; the proposal names option (b) — a declared measure applied by `auto` — each time a person reviews it | §7.2; ADR 0034 block pending (§12) |

## 12. Open — the owner's choices

- **The ADR block for §7.2.** ADR 0034/D11 says a change applies when it "beats the champion by the point's
  margin"; the five answers in §11 replace the margin with the test. A new block of ADR 0034, superseding that
  part of D11 only, waits for the owner's acceptance of its text.

The traces design records its own decisions ([decision-traces](decision-traces.md) §13).

## 13. Resume point

**Written:** this target design; the [specification](decision-module.spec.md); ADR 0034 D02, D04, D05, D10, D11,
D13. **Built:** nothing. **Not verified:** every scenario of the specification is specified, not green; no
embedding or decision-model adapter is probed.
