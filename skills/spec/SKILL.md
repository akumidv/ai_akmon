---
name: spec
description: Routes the specification cycle — explore, propose, apply, verify, land — to the tool command or the spec-flow stage that carries each verb. Use when the owner or a brief says to write, check, build, verify or land a specification, when an athlos's steps are scenario ids, or when asked where a change stands against its specification.
metadata:
  owner: akmon
---

# spec

The one entry to the specification cycle. It **routes and owns no rule**: the stages, their exits and the scale
are in [spec-flow](../../pipelines/spec-flow.md), the notation and its checked rules in the specification check, and
the mechanics in `akmon tool spec` (`npx akmon tool spec` in a Node project). Say which verb you mean; each names
where to go.

## Verbs

### explore

Try a hypothesis before a design depends on it: [stage 0](../../pipelines/spec-flow.md#stage-0-explore).

### propose

Write the design and its specification, then check it: [stage 1](../../pipelines/spec-flow.md#stage-1-specify),
and `akmon tool spec check`.

### apply

Build an athlos from its scenarios: [stage 3](../../pipelines/spec-flow.md#stage-3-implement), and `akmon tool
spec show <athlos>` for where each step stands.

### verify

Prove the named tests pass and the check is clean: [stage 4](../../pipelines/spec-flow.md#stage-4-verify), `akmon
tool spec verify <athlos>` and `akmon tool spec check`.

### land

Make an athlos's requirements the contract: [stage 5](../../pipelines/spec-flow.md#stage-5-land). `akmon tool spec
land <athlos>` previews; `--apply` writes it and prints the commit to make.
