# B6 — The pilot tool

> Block of the [work-orchestration track](README.md) · ergon **A90** · specification
> [pilot-tool.spec.md](../../specs/work-orchestration/pilot-tool.spec.md) · decisions: [ADR 0034](../../adr/0034-work-orchestration.md) D06
> (the offline pilot tool travels with its JavaScript twin), D07 (its return half, defects closed here).

## 1. The problem

A paired measurement of a delegate — the same work given to a carrier with a frozen input, and its return
checked before it is used — exists in the other project as a pilot tool. Its input half decides what a delegate
may see; its return half decides what of the answer is trusted. Both were written there and carry defects that
were found only in use. The method travels; the tool is rebuilt here with the defects closed.

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| the other project's pilot tool, input and return halves, on a routing branch of that project | the other project | its parked routing branch (see the track's cleanup, ergon A83) |
| the launch layer that a paired run starts carriers through | [B1](launch-and-routing.md) | `tools/model_routing/launch.py` (to be built) |
| protected zones and the spec of a pilot | the source at a pinned commit | — |

## 3. The design

### 3.1 The input half (A90.1)

`base` → `snapshot` → `gate` builds a **frozen input** from an approved commit: it prints digests and no file body,
and launches nothing. The protected zones come from the source at the pinned commit; a spec narrows them and never
widens them. The **gate** proves that every case can fail — a case that cannot fail is refused.

### 3.2 The return half (A90.2)

The return half lands with its five defects closed in both implementations (ADR 0034/D07):

- a cited file and line must exist;
- a case id is validated before it is rendered;
- a mixed finding loses its label when its justification is withheld;
- a recipient outside the enum is refused;
- a refusal never echoes unvalidated child text.

### 3.3 Where it travels

Python in `tools/delegate_pilot/` and its JavaScript twin in `js/tools/delegate_pilot/` (ADR 0020), with the same
results on the same cases; registered as every new tool is ([track README](README.md) § Registration).

## 4. Grounds

**The gate proves its cases can fail.** A pilot whose cases cannot fail measures nothing; the gate is the check on
the check.

**A spec narrows, never widens, the zones.** The zones are the source's, at a pinned commit, so a spec cannot hide
a protected path from the pilot.

## 5. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-PILOT-TOOL**, **D-PILOT-RETURN** | as recorded: the tool and its return half travel with their twin | ADR 0034/D06, D07 |

## 6. Open

None.

## 7. Resume point

**Written:** this design; the [specification](../../specs/work-orchestration/pilot-tool.spec.md).

**Built:** nothing here. The input half is read from the other project's parked routing branch when A90.1 starts;
that branch is the source, and nothing in the tree names the other project.
