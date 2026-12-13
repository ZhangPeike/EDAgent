# Slice 2A progress ledger

Plan: docs/superpowers/plans/2026-12-13-slice2a-deterministic-core.md

Task 1: complete (commits 8f9994e..74d59b0, review Approved; minor: test coverage breadth, env-sensitive config test, error-type polish, parts_cache file-vs-dir design note)
Task 2: complete (commits 74d59b0..089f7e0, re-review Approved; fixed supply-envelope fabrication; minors: 伏 unit, mixed battery+USB wording, voltage-anywhere over-rejection)
Task 3: complete (commits 089f7e0..1d61ee7, re-review Approved; fixed 5V-envelope/retry/LCSC-id validation; minors: source field untested, prompt tells model not to output LCSC)
Task 4: complete (commits 11d6a18..3eae891, re-review Approved; fixed floating RESET, 10% timer tolerance vs TMR-001, BOM key/value invariants; minors: param name semantics, stale text)
Task 5: complete (commits 3eae891..6a506f6, review Approved; fixed UART cross silent-skip by numeric pins; minor: pre-existing ch340n fixture pins inconsistent with verified map)
Task 6: complete (commits 6a506f6..e5e1cbd, re-review Approved; scoped catalog exclusion, aligned verified MPN, hardened cache; minors: None-branch test, self-scan edge)
Task 7: complete (commits e5e1cbd..2d561b7, review Approved; minors: distinct-pin count, unresolved-part guard, doc aliasing, negative-check coverage)
Task 8: complete (commits 2d561b7..14a18e3, re-review Approved; fixed id/wrong-type lock bypass; minors: unknown-id fallback, None-value delta, assertion breadth)
Task 9: complete (commits 14a18e3..662e8d5, review Approved; fixed new-file rollback and manifest traversal; minors: empty dirs, restore.json on failed apply, symlink edge)
Task 10: complete (commits 662e8d5..9f6a953, re-review Approved; fixed schema short-circuit, all locked types, malformed-board crash; minors: explicit-selection guard, locked shape/unknown types)
Task 11: complete (commits 9f6a953..56beea7, re-review Approved; fixed offline tests, cost-repair persistence, report hardening; minor: cmd_verify malformed-board fallback)
Task 12: complete (commits 56beea7..891b10a, re-review Approved; fixed non-555 silent no-op with shape guard; minors: idempotent checkpoint, protel layout)
Task 13: complete (commits 891b10a..b2311b7, review Approved; README clarified offline/checkpoints/archive; minors: invariant assertions, dead imports)

## Final whole-branch review fix wave (Slice 2A, 2026-12-13)
- Critical: `repair_decoupling` now only cites a cap that physically bridges the IC's rail and GND, is not already credited, and is >=100nF; `op_decoupling_present` re-verifies `source_ref` connectivity and never credits one cap to two ICs. Added off-rail and no-valid-cap tests.
- Unknown/missing LCSC now raises `DesignError` in `selection_from_board` and is a `validate_consistency` error (BOM can no longer silently undercount). Added mutation test.
- `_run_checks` now fails interface-check on zero executable/evaluated rules and on `op error` skips; non-executable evidence skips stay expected. Added zero-rules and malformed-peripheral tests.
- Locked `board_outline` compares width/height/shape (missing key fails); unknown locked types fail closed. Added shape and unknown-type tests.
- 555 rejects non-red LED colors; CH340N honors `indicators` (base wiring retained, conditional D/R/nets/peripherals). Added tests (default remains 13 parts/12 nets).
- Ledger provenance: planner defaults and LLM proposals are `derived` with truthful origin. Added default/explicit/LLM tests.
- `revise` builds D2/R10-R12/SW2/R13 from the catalog instead of hardcoded metadata.
- Docs/packaging refreshed (pyproject description, plan status, README install note).
- Full suite: 165 passed (baseline 153).

## Re-review fix wave (Slice 2A, 2026-12-13)
- `plan()` now stamps `doc["provenance"]["planner"]="llm"` on acceptance (preserving existing keys), so `build_ledger` attributes the real LLM path as `derived` / `LLM 提案（已校验）`. Added orchestration and end-to-end ledger tests.
- CH340N `indicators`: `None` still means all three; empty list or unknown token now raises `UnsupportedRequest` (no more silent drop/default). Added empty and unknown-token tests.
- `_locked_failures` for `board_outline` now compares every key in the locked value, not just width/height/shape. Added extra-key (`diameter_mm`) mismatch test.
- Full suite: 171 passed (baseline 165).
