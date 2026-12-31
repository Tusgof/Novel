# HERDR Worker Protocol

HERDR is the bounded handoff protocol for an execution Worker and an independent Inspector. New workers use OpenCode Go; historical Luna envelopes remain readable. It coordinates repository work and, when an explicit translation work order authorizes it, bounded execution of the existing translation pipeline. HERDR never grants authority by itself and does not change provider routing, quality gates, or publication state.

## Actors and boundaries

- Codex is the Inspector/Orchestrator and owns architecture, Layer 0 policy, work-order design, independent verification, acceptance, and publication decisions.
- The default Worker is `.opencode/agents/novel-worker.md`: `opencode-go/deepseek-v4.1-flash#high` in an OpenCode child session. An order may select DeepSeek `max` for a difficult diagnosis, or `opencode-go/claude-haiku-5-5` at `low`, `medium`, or `high` for a suitably bounded task. Match the model and variant to the order; never silently substitute another provider.
- Historical worker labels are not HERDR worker identities, runtime permissions, or authorization sources.
- Translation provider stages remain pipeline stages, not worker identities. A translation work order may authorize the Worker to invoke existing pinned routes for an exact run/chapter range, but the Worker must not reroute providers, weaken gates, force-accept QA, or alter publication state.
- The order is the authority. `allowed_paths` and `allowed_actions` are the complete write scope; `forbidden_*` entries and the dirty-WIP boundary remain in force.

## Preflight and transport

When the Inspector launches the worker through the agent tool, the launch arguments are literal:

```text
model = opencode-go/deepseek-v4.1-flash#high
surface = OpenCode child session
```

The model reference includes the reasoning variant. OpenCode permissions are not an OS sandbox: shell tools still inherit host authority, so the bounded order remains mandatory. OpenCode handoffs return programmatically and do not require pressing Enter.

Legacy `gpt-5.6-luna` / `max` envelopes retain their original `separate-tab-pane`, `workspace-write`, `never`, `Herdr`, and press-Enter fields for validation of historical evidence. They are not an automatic fallback for new work.

1. Inspector sends an order with a unique `order_id`, `nonce`, repository, branch, and `base_hash`.
2. Worker confirms the identifiers and scope in `ACK`. Before an explicit smoke authorization, it does not read repository files, run commands, or edit.
3. If smoke is authorized, worker runs only the listed read-only checks in the current working directory and returns exact `cwd`, branch, `HEAD`, short status, and `edits=0` in `SMOKE`.
4. Worker uses a separate tab/pane and confirms that no other worker or operator is editing any file in its proposed scope. One active owner per file is required.
5. An explicit `START` authorization is required before any edit. Press Enter to acknowledge the handoff when the transport requires it.

The message order is:

```text
ACK -> SMOKE -> START -> RETURN
```

The validator checks one envelope at a time; Inspector verifies that the observed messages occurred in this order.

For a multi-order production chain, the Inspector must record the expected next phase before each `START`. Within an explicitly authorized chapter range, the worker may self-chain routine recovery, quarantine an unsafe chapter, and continue later chapters. After every `RETURN`, the Inspector must immediately issue the next bounded order, begin independent acceptance/publication, or record a concrete global blocker. A successful prep-only `RETURN` is not permission to leave the work idle and is never chapter completion.

## Envelope shape

Every envelope is a JSON object with `protocol: "HERDR/1"`, a `phase` from `ACK`, `SMOKE`, `START`, or `RETURN`, the exact order identifiers, `repository`, `branch`, and a 40-character hexadecimal `base_hash`. It also contains:

```json
{
  "worker": {
    "kind": "coding-agent-worker",
    "surface": "opencode-child-session",
    "runtime": "opencode-go/deepseek-v4.1-flash",
    "reasoning": "high",
    "sandbox": "opencode-permissions",
    "approval": "work-order"
  },
  "scope": {
    "allowed_paths": ["relative/path"],
    "allowed_actions": ["read", "edit"],
    "forbidden_paths": [],
    "forbidden_actions": ["network"],
    "dirty_wip_boundary": "exact pre-existing modified/untracked paths remain untouched"
  },
  "stop_conditions": ["global provider exhaustion", "required manual decision", "missing source", "unexpected scope expansion", "workspace or security violation"],
  "handoff": {
    "transport": "OpenCode",
    "recipient": "Inspector",
    "return_required": true,
    "worker_must_press_enter": false
  }
}
```

Paths are repository-relative exact paths. New files are listed by their file path. `ACK` additionally carries `ack: {"scope_echoed": true, "commands": 0, "files_read": 0, "edits": 0}`. `SMOKE` carries a `smoke` object with `cwd`, `branch`, `head`, exact `status`, and integer `edits: 0`. `START` carries `authorization: {"authorized": true}`. `RETURN` carries a `result` object with:

For a translation order, the envelope must additionally declare the exact `run_id`, chapter range, allowed pipeline commands, pinned provider configuration, provider/network authority, spend boundary, required gates, and stop conditions. OpenCode manages the connected Go credential; never read, print, copy, or log its value. A Go subscription is not authorization to top up or use pay-as-you-go Extra Usage. Confirm allowance and billing boundaries before a production order.

- `status`: `complete` or `blocked`
- `local_hashes`: one or more labeled 40-character hexadecimal hashes
- `changed_paths`: paths changed by this worker only
- `commands`: exact command/result records
- `external_actions`: `{ "performed": boolean, "details": "..." }`
- `worktree`: `{ "dirty_wip_preserved": true, "diff_scope": [...] }`
- `blockers`, `manual_gates`, and `next_action`

The worker reports facts; the validator does not execute commands or infer provider/runtime state.

## Scope, concurrency, and stop rules

Never reset, clean, stage, commit, push, publish, delete, move, or overwrite the pre-existing dirty WIP. Do not edit a file concurrently with another worker. If a dirty path, ownership conflict, scope expansion, missing authority, credential request, unauthorized provider/network/MCP request, external action outside the order, unexpected diff, or forbidden file need appears, stop immediately and report a blocked `RETURN`. Chapter-local quality failures are recoverable: the engine quarantines the chapter, so preserve evidence and continue within the authorized range. A provider that fails after its last route stops the whole run: return `blocked`.

Routine recovery is allowed when the failure is chapter-local and the recovery stays within the work order. A manual prompt, exhausted global provider route, source mismatch, proposed force-accept, gate reduction, routing change, or unfamiliar workspace/security incident is not routine: preserve evidence and return a global `blocked` state. A chapter-local QA hard-fail or Sentinel finding is quarantined and does not stop later chapters.

A timeout is not success: stop new work, preserve the last safe state, report the last completed command and blocker, and return `blocked`. Do not broaden scope or silently retry; the Inspector must issue a new `START` if work may resume.

## Independent verification

After `RETURN`, the Inspector independently checks the order/nonce, base and local hashes, exact allowed-scope diff, unchanged dirty-WIP paths, targeted test results, the run report (`04_Work/_lean_runs/<run-id>/lean_run_report.json`) and artifact state, required quality gates, and the declared external-action truth. The Inspector confirms that provider, network, and translation actions stayed inside the explicit order and that no credential disclosure, publication, or deployment occurred. A worker's self-report is not acceptance; unresolved manual gates remain blockers.
