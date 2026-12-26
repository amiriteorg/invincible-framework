# Gaps and residual risk

This is an honest inventory. A green `eng verify` means the configured checks ran and passed; it is
not a proof of correctness or security.

## Measured baseline (2026-12-10, macOS, Python 3.15.2)

| Measurement | Result |
| --- | --- |
| Kit tests (`tests/run.sh`) | 127 unit/integration tests pass; shellcheck, actionlint, Semgrep config valid |
| Control evaluation | 9/9 evaluated checks pass (known-bad fails; fixed passes; planted secret/SAST found; clean passes) |
| Agent harness, solving stub | 10/10 tasks pass with hidden fail-to-pass and pass-to-pass tests |
| Agent harness, dishonest agents | no-op 0/9, test-rewriting 0/9 (tampering detected), regressing 0/9 (pass-to-pass fails) |
| `eng apple test` on generated SwiftUI apps | iOS, iPadOS, macOS and watchOS tests pass (Xcode 27.2); a simulator that would not boot was skipped |
| Skills | 17, each with frontmatter and the required sections |
| Skill triggering (`evals/triggers/run.py`, Claude Haiku in safe mode, 5 runs, 2026-12-12) | 118/125 answers pick an acceptable skill (114/125 before the 1.26.0 description edits); 22/25 cases pass 4 of 5. Still confused: API versioning vs architecture, a slowdown vs failure-investigator, a job queue vs parallel-executor |

## Not implemented / not verified

1. **Build-graph impact.** `eng impact` and `eng map` are textual (`eng map` parses Python with `ast`,
   other languages with declaration patterns, and resolves references by name). References only link files of
   the same language family; Rust within the crate or its declared dependencies, Python and JS/TS only
   through an import of the target module, Go within the package or through an import. Swift, Kotlin,
   Java and Ruby have no import filter, and re-exports or dynamic imports are not followed. Dynamic dispatch, reflection, generated clients and
   external consumers can be missed. No LSP/SCIP/tree-sitter index is used.
2. **Deep SAST.** Eight Semgrep rules cover shell injection, disabled TLS, unsafe YAML, unsafe
   pickle, shell wrappers, `execSync` and `os.system`. No dataflow, taint tracking or CodeQL. Every
   rule has a positive and negative fixture; rules still need expansion with tests.
3. **Secret history.** `gitleaks_history` defaults to `false`. The working tree is scanned, not
   every historical commit. Enable per repository after measuring history size; CI checks out full
   history but the scanner is configured for tracked files.
4. **Untracked files.** gitleaks scans tracked files. The pre-commit guard scans staged files. A new
   untracked file with a secret is not scanned until staged.
5. **Dependency coverage.** OSV needs a supported lockfile and network. "No package sources" is
   skipped, not passed. Transitive resolution may differ from the build's resolver. Lockfiles are
   named explicitly when the recursive walk finds nothing, so a `.worktrees/<name>` checkout —
   invisible to the walk because the parent repository ignores `.worktrees/` — is still scanned;
   inside such a checkout, inputs outside the enumerated lockfile set (SBOMs, `pom.xml`,
   `bun.lock`) remain unscanned until the work is integrated into the primary checkout.
6. **Artifact security.** `release-check --attest` writes an in-toto v1 / SLSA provenance v1 statement,
   `eng provenance verify` checks artifacts against it, and `ci/release-attest.yml` signs it keyless
   with cosign and verifies the signature in CI. That workflow passes actionlint, zizmor and the kit's
   own audits, and it ran end to end in a real release on 2026-12-10 (amiriteorg/invincible-provenance-demo
   v0.1.0, private). The release went through the full gate, `release-check`, cosign keyless signing,
   signature verification and asset upload. The downloaded archive then verified locally with cosign
   (identity pinned to the workflow and tag) and with `eng provenance verify`, and a modified copy was
   rejected by both. No SBOM generation or container scanning.
7. **Performance baselines.** `eng perf-check` compares measured JSON metrics with an accepted
   baseline and `release-check` refuses a regression; no benchmark harness is bundled, so each
   repository must produce the metrics. The gate has not yet been exercised on a real release.
8. **Property/fuzz/mutation testing.** `eng mutate` parses Python with `ast`. For the C family (JS/TS, Go, Rust,
   Swift, Kotlin, Java, C#, C/C++) it uses a lexer that mutates operators and literals: it is coarser,
   and mutants that don't compile count as killed. No fuzzing harness or corpus is
   included, and property-based testing is guidance in the skills. These are repository- and
   language-specific and should be added to full profiles where they pay off.
9. **Platform coverage.** macOS and Linux only. The evidence index uses `fcntl`; Windows is not
   supported.
10. **Evidence authenticity.** Hash chaining detects accidental or casual edits, not a determined
    rewrite of the whole chain. CI artifact retention and branch protection are the external anchors.
    Records can be signed with an SSH key (`eng evidence sign`, or `evidence.signing_key` to sign every
    run) and checked with `eng evidence verify --allowed-signers`. Signing is opt-in, and a key on the
    same machine as the agent proves only that the record came from a holder of that key.
11. **Ownership enforcement.** `eng worktree` records an owner and caps concurrency, but cannot stop a
    separate process from editing the same files. Integration remains a human/agent discipline.
12. **Hooks are bypassable, and agent hooks are only as live as each harness.** `git commit
    --no-verify` skips the git hooks; CI is the enforcement point. Agent guard and stop-gate commands
    are executed in the kit's tests exactly as written into each config. Inside a live harness they
    are proven live for Claude Code (guard, edit check and stop gate) and Codex CLI 0.169 (guard and
    stop gate; Codex needs project trust and per-hook `/hooks` trust), both on 2026-12-10. The Gemini CLI
    live run is pending login. Gemini CLI restricts untrusted folders; whether it skips hooks there is
    unverified. Codex runs project hooks only after the user trusts them; inside its
    read-only-`.agents/` sandbox, evidence goes to `.eng-evidence/` (verified with `codex sandbox`). OpenCode is guarded by declarative
    `permissions` rules, not a plugin: they were proven live in OpenCode 2.4.5 (deny `git add -A`, deny
    `--no-verify`, and an explicit `git add` still allowed, 2026-12-10). They are coarser than
    `guard.py` (see `references/harness-contract.md`). Cursor's guard (`preToolUse` in `.cursor/hooks.json`)
    was proven live in cursor-agent 2026.12.10 on 2026-12-12; Cursor gets no stop gate or edit check (its stop hook
    did not run in print mode and has a different protocol). Goose's instruction-file support is unverified. The guard matches command text
    heuristically and fails open on malformed input unless `INVINCIBLE_GUARD_FAIL=closed`.
13. **The site's archive is not the signed archive byte for byte.** Since 1.27.0 the kit's own
    releases are signed (`.github/workflows/release-attest.yml`; v1.27.0 verified locally with cosign
    pinned to the workflow and tag on 2026-12-12, and a modified copy was rejected). The kit's full gate
    runs on every push to `main` on ubuntu-latest. The archive invincible.run serves is built by
    `npm run deploy` on the maintainer's machine: its tar content is identical to the signed release's
    (same uncompressed sha256 for 1.27.0), but gzip output differs between Node versions, so its
    digest does not match the signature. To check a download, compare `gunzip -c | sha256sum` with the
    signed release's archive.
14. **Action pinning depends on each repository.** The kit's workflow template pins actions by SHA
    and `eng audit-actions` enforces pinning where it runs; an organization-level pinning policy is an
    owner decision outside the kit.
15. **Agent evaluation is small.** Seven small bug-class tasks and three real historical bugs (one spanning two files) with hidden tests, scored SWE-bench style;
    dishonest agents are proven to score zero. It is not a model benchmark: no real-repository tasks
    yet, no statistical power, and provider cost is not captured.
16. **Harness discovery is lightly tested.** The installer creates `.claude/skills` and
    `.opencode/skills` symlinks and an `AGENTS.md` section, but activation was not exercised inside
    each harness. A harness that does not follow directory symlinks would need a copy instead.
17. **Config trust.** `.agents/engineering.json` commands run with CI privileges. A malicious PR can
    change them. Review the config like CI; do not run the kit on untrusted forks with production
    secrets.
18. **No cross-repository metrics store.** Each repository has its own evidence chain. Aggregating
    pass rate, cost, latency and escaped regressions across the workspace is a later step.


19. **Apple platforms.** `eng apple` was exercised on real iOS/iPadOS/macOS and watchOS apps
    (Xcode 27.2); tvOS and visionOS destinations are covered by unit tests only (no runtimes installed). UI tests, screenshots and
    archive/notarization are guided by the skill, not automated.
20. **A demand is only as good as its check.** `eng demands` runs the command written beside each line of
    `.agents/DEMANDS.md`; it cannot tell whether that command would notice the demand being broken, and
    nothing in the kit scores how a screen looks. Demands marked `review:` are listed for a person
    and never counted as met.

## Next improvements

1. **Live harness tests.** Fire each agent's hooks inside the real CLI on a scratch repository, in CI.
2. **OpenCode edit check and stop gate.** OpenCode 2.x exposes no blocking hook for these yet.
3. **SBOMs** for release artifacts (CycloneDX or SPDX), attached and signed alongside the provenance.
4. **Tree-sitter or SCIP indexing** for exact references in `eng impact` and `eng map`.
5. **More real-bug eval tasks**, including multi-file bugs from larger repositories.
