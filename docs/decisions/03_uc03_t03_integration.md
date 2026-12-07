# ADR 03: Integrating T07 repair with T03 execution

Status: Accepted for this feature implementation.

## Problem

T03 returned aggregate pytest counts and a native Git working-tree diff. T07 must
identify a previously passing test that disappears, and report changes relative
to the start of a seeded bug run, including untracked reproduction tests. Counts
and native Git diff alone cannot establish those properties.

## Decision

- Extend `RunTestsInput` additively to accept multiple selectors and fractional
  timeouts. Existing string selectors continue to work.
- Extend `RunTestsOutput` with a default-empty per-test `outcomes` mapping and a
  `network_isolated` flag. Use the same explicit pytest root for targeted/full runs.
- The T07 adapter fails closed on missing per-test evidence. It requires an OS
  network namespace; the T03 compatibility fallback is not enough for this mode.
- Keep patch execution in T03 and invoke it through ToolRegistry, SecurityPolicy
  and HITLGate. The adapter never enables the assertion-override flag.
- Bind a host-owned snapshot diff consumer under `git_diff` in a copied registry.
  It performs guarded, bounded reads and includes new files without Git staging,
  commits or changing the default registry. Reject incomplete/oversized evidence.
- Keep the existing T04 localization contract read-only. Compose it with the
  separate host-injected repair backend instead of granting all IssueAgent skill
  consumers new write permissions.
- Preserve actual provider usage; mark estimates and unavailable prices explicitly.
  Separate scripted-model mechanism tests from live hidden-test acceptance.

## Consequences

T03 callers retain the previous output fields. T07 can now verify test identity
and report complete run-relative changes. The host must create a fresh isolated
workspace and construct the adapter once before repair. Snapshot contents and
approval state are not model arguments. Linux namespace support is required for
the production runner. Standalone approval returns `needs_user`; a persisted
repair-session resume API is not provided by this increment.
