# Changelog

## 1.30.0 — unreleased

- **Your demands, in the gate.** `.agents/DEMANDS.md` holds what the owner asks of every change: quality,
  speed, look and rules, in the owner's words. Each line names a command that fails when it is broken,
  or what a person has to look at. `eng demands` refuses a line with neither, `eng demands --run`
  runs the commands, and `eng verify` lists what still needs a person, and says so when a profile
  leaves the demands out. Setup (`BOOTSTRAP.md`, step 4) asks for them; an upgrade never touches the file.
- **`eng verify` names an optional command that failed.** A command with `"required": false` could fail
  and leave no trace in the verdict; it is now listed as unverified.
- **`eng detect` no longer counts the installed kit.** A small Node project was reported as Python,
  because `.agents/` was counted and `.mjs` was not.
- **invincible.run writes the setup prompt.** Pick your agents, what you are building and what you
  expect of it, and copy one prompt. Nothing you type leaves the page.

## 1.29.0 — 2026-12-12

- **Codex plugin.** `codex plugin marketplace add amiriteorg/invincible-framework`, then
  `codex plugin add invincible@invincible`, installs the 17 skills. The marketplace is
  `.agents/plugins/marketplace.json`, where Codex looks, and the manifest is `.codex-plugin/plugin.json`.
  The test that keeps versions in step now covers it too.

## 1.28.3 — 2026-12-12

- **The Gemini extension installs its skills.** Installed from GitHub, 1.28.2 loaded no skills.
  Gemini's installer copies the repository and rewrites the `skills` symlink to a temporary
  directory it then deletes, both from a release and with `--ref main`. Each release now carries
  `darwin.invincible.tar.gz` and `linux.invincible.tar.gz`, which hold the extension as real files.
  Gemini picks these by platform name, and they are listed in the release's signed provenance.

## 1.28.2 — 2026-12-12

- **Gemini CLI extension.** `gemini extensions install https://github.com/amiriteorg/invincible-framework`
  loads the 17 skills. The root gains `gemini-extension.json` and a `skills` link to `kit/skills`,
  where Gemini looks. A test keeps the extension's version equal to `kit/VERSION`.
- **Guard: read-only git on evidence paths is allowed.** These were denied as edits:
  `git check-ignore`, `log`, `diff`, `ls-files`, `blame` and other read-only subcommands naming an
  evidence path. `--output`/`-o` still counts as a write.
- **Guard: `--opt=<path>` into evidence is denied.** `git diff --output=.agents/evidence/x` and
  `cp --target-directory=...` were missed, because the path follows an `=`.

## 1.28.1 — 2026-12-12

- **web-platform's frontmatter is valid YAML.** Its description had an unquoted `: `. Claude Code
  tolerated it, but `npx skills add` (a strict parser) silently skipped the skill, and found 16 of
  17. A test now holds every skill's frontmatter to strict YAML for unquoted values.
- **Other agents can install the skills with `npx skills add amiriteorg/invincible-framework`.**
  This lists and installs the 17 skills for Cursor, Codex, OpenCode and others. The curl install
  still adds the gates.

## 1.28.0 — 2026-12-12

- **Claude Code plugin.** `/plugin marketplace add amiriteorg/invincible-framework`, then
  `/plugin install invincible@invincible`, loads the 17 skills, plus `/invincible:install`. That
  command asks first, then runs the installer and the bootstrap checklist to add what the skills rely
  on: the `eng` CLI, guards, stop gate and CI gate. A plugin cannot carry per-repository gates, so
  the curl install stays the way to set up a repository. A test keeps the plugin's version equal to
  `kit/VERSION`.

## 1.27.0 — 2026-12-12

- **`release.changelog` names the changelog `release-check` reads.** It defaults to `CHANGELOG.md`
  at the root. A monorepo can point it elsewhere (this repository uses `kit/CHANGELOG.md`). A path
  outside the repository fails the check.
- **The release template says to turn off toolchain caches.** zizmor flags `setup-node`'s default
  package cache in a tag-triggered release job as a cache-poisoning risk.
- **Invincible's own releases are signed.** `.github/workflows/release-attest.yml` builds the kit
  archive on a version tag. It runs the full gate and `release-check`, signs the provenance keyless
  with cosign, and uploads archive, statement and Sigstore bundle to the GitHub release.
  `docs/rollback.md` is the rollback plan.
- **The repository is public** at github.com/amiriteorg/invincible-framework.

## 1.26.0 — 2026-12-12

- **Skill-trigger eval.** `kit/evals/triggers/run.py` offers all 17 skill descriptions at once and
  asks a model which skill fits each of 25 requests. The requests include near misses that need no
  skill, and each run counts how often one skill's description is mistaken for another's. It calls
  a model, so it is run by hand after a description changes, not in the offline gate. The default
  is Claude Haiku in safe mode, run from an empty directory. An unisolated first run picked the
  user's own skills and over-picked code-review. `--agent` takes any CLI. Offline tests drive it
  with fake agents. Adapted from BMAD-METHOD's bmad-eval trigger and matrix modes (MIT).
- **Sharper skill descriptions.** The eval found collisions, and six descriptions now separate them:
  - architecture says it is not for behavior-preserving restructuring or interface versioning;
  - contract-guardian covers a new API version that old clients must keep working with;
  - safe-refactor covers splitting large classes;
  - performance-engineer covers anything that got slower;
  - failure-investigator sends slowdowns to performance-engineer;
  - parallel-executor no longer starts with "Split", which pulled in refactoring requests.

  Over 5 runs, 118/125 answers were correct, up from 114/125. That is within run-to-run noise, and
  three cases remain ambiguous (see `docs/GAPS.md`).

## 1.25.0 — 2026-12-12

- **`eng redgreen` proves a regression test.** The standard has always asked for "red before the fix,
  green after"; now it can be run instead of claimed. `eng redgreen --test <cmd> [--base origin/main]`
  copies the working tree to a scratch directory and runs the tests. Then it backs out every
  non-test file changed since the merge base and runs them again: they must pass with the fix and
  fail without it. A timeout without the fix is not counted as a failure. Committed and uncommitted
  changes are both covered, and the checkout is never touched. Test files are recognized by common
  paths, or by `--tests GLOB`. Exit 0 means proven, 1 not proven, 2 nothing to prove. The
  regression-guardian and failure-investigator skills use it. Adapted from Superpowers'
  verification-before-completion (MIT): revert the fix, watch the test fail, restore it.

## 1.24.0 — 2026-12-12

- **Cursor is a guarded harness.** `--agents cursor` (and `auto`, when `cursor-agent`, `.cursor/hooks.json`
  or Cursor rules are present) adds the guard to `.cursor/hooks.json` as a `preToolUse` hook in
  Cursor's flat format. It keeps existing hooks and never adds a duplicate. Proven live with
  `cursor-agent` 2026.12.10: it denied `git add -A`, a write into evidence and `git reset --hard`,
  and allowed explicit staging and ordinary writes. Cursor gets no stop gate: its stop hook did not
  run in print mode and uses a different protocol. Its `ask` did not ask, so the guard denies there.
- **Reuse before writing.** The change lifecycle gains a seven-step ladder before new code: does it
  need to exist, does the codebase, the standard library, the platform or an existing dependency
  already do it, can it be a line, and only then the smallest new code. Validation, error handling,
  security, accessibility and tests are never cut to shrink a change. Adapted from Ponytail (MIT).

## 1.23.0 — 2026-12-10

Fixes for CodeRabbit's review of the rollout to polycore (WCKDai/polycore#65). Each fix has a test that
fails on 1.22.0.

- **Guard:**
  - `$(...)` and backticks inside an unquoted heredoc are checked, because they run.
  - A single `&` separates commands (`true & git add -A`). `2>&1`, `>&2` and `&>file` stay redirects.
  - A patch's `*** Move to:` destination is checked like any other written path.
- **Freshness:**
  - **A failed git command no longer counts as a clean tree.** A failing external diff printed
    nothing and was read as clean. Dirtiness now comes from `git status --porcelain`, and any
    failure counts as changed.
  - **Content identity covers file mode and raw bytes.** A record no longer covers a later
    `chmod +x`, or a CRLF rewrite under eol normalization. The identity uses `hash-object
    --no-filters`. When both the record and the current state have this identity, it alone decides.
  - **The stop gate lets the agent finish when evidence cannot be written anywhere** (disk full,
    read-only checkout), saying the work is unverified. Before, it blocked until a person interrupted.
- **Release:**
  - `release-check` applies `release.require_performance` and `release.require_sbom` from
    `engineering.json`, even when the caller passes no flags.
  - The `release-attest.yml` template:
    - runs in a `release` environment, so required reviewers gate publishing;
    - keeps `dist/` out of the clean-tree test;
    - no longer uses `--clobber`, which deletes published assets before replacing them;
    - notes where to add the performance inputs.
  - `eng provenance verify` no longer crashes on a statement with no dependencies.
- **Other:**
  - The Go preset fails when `gofmt` itself fails or is missing.
  - Impact analysis and TOML syntax checks work without `tomllib` (Python < 3.11).
  - **`eng mutate --build <cmd>`** reports mutants that don't build, or that time out, as invalid,
    not killed. They are left out of the score.

## 1.22.0 — 2026-12-10

- **A full run that skips security cannot authorize a release.** `eng verify --profile full
  --skip-security` used to record a passing full run, and `release-check` accepted it. It is now
  `blocked` (exit 2) with "full-profile security checks were skipped". Found by running
  WCKDai/platform's test suite against the kit (LAB-1).

## 1.21.0 — 2026-12-10

- **The pin audit reports errors instead of a false clean.** This is the last part of WCKDai/platform's
  hardening (LAB-1). Platform's audit uses a YAML parser; the kit stays stdlib-only, so it accepts one
  readable shape, `uses: owner/repo@ref` on one line.
  - **Now errors:** quoted, single-quoted or escaped `uses` keys; flow mappings; a value on the next
    line or in a block scalar; anchors, aliases, merge keys and tags; multiple documents; non-UTF-8
    or oversized files; symlinked files or directories. Each of these used to hide an unpinned action
    from the old line reader, which then reported clean.
  - **Exit code:** 2 means the audit is incomplete.
  - **Templates:** installed templates in `.agents/ci/` are audited too.
  - **Not errors:** shell inside `run: |` blocks, `!` in `${{ }}` expressions, and "uses:" inside
    strings stay text.
  - **Checked on real workflows:** polycore, sovware, platform, omnid and amity report no false
    errors.

## 1.20.0 — 2026-12-10

- **The gitleaks scan copy matches what's committed and is never published.** More hardening from
  WCKDai/platform's fork (LAB-1).
  - The copy is built from the git index, the same content the guard scans. Before, it skipped
    tracked files under build-like directories (`dist/`, `node_modules/`, ...) and files missing on
    disk.
  - A file that can't be listed, read or written makes the scan an error. Before, it was silently
    dropped and the scan could still pass.
  - The copy lives in a temporary directory that is always removed. It used to stay in
    `.agents/evidence/`, which CI uploads as an artifact, so any secret in it was published with the
    evidence.
  - Paths in the report are relative to the repository.
  - Directories without git (archives, synced copies) are still copied from disk; a copy failure
    there is an error too.
- **The guard no longer blocks printing the evidence path.** `echo`/`printf` that only name
  `.agents/evidence` (for example, writing a `.gitignore`) are allowed. Redirecting into the evidence
  directory is still denied.

## 1.19.0 — 2026-12-10

More hardening from WCKDai/platform's fork (LAB-1). `release-check` now trusts only a record that can
vouch for the commit:

- **Intact.** Its content hash and its index hash must agree. Before, a record edited after the fact
  was still accepted.
- **Valid schema.** It must have the `eng-evidence/v1` schema.
- **Inside the evidence directory.** `--evidence ../../x` and index entries that point outside are
  ignored.
- **About the commit, not the working tree.** It must be a passing full run of exactly HEAD, on a tree
  that was clean from start to finish. A record taken while uncommitted edits were present no longer
  releases the commit after those edits are reverted.

## 1.18.0 — 2026-12-10

Hardening carried over from WCKDai/platform's fork of the kit (LAB-1). Its test suite caught behaviour
the kit lacked:

- **The guard scans what gets committed, not the disk.** `eng guard` reads each staged file's blob
  from the git index with one `git cat-file --batch`. Before, a secret could be staged and the disk
  copy then cleaned: the guard passed, and the commit carried the secret. A secret that exists only on
  disk, unstaged, is no longer reported.
- **Type changes are scanned.** A symlink that becomes a regular file brings new content, and the
  staged diff now includes type changes (`T`).
- **`--all` scans every tracked file**, including ones in `dist/`, `node_modules/`, `target/` and
  similar directories. If a file is tracked, it gets committed.
- **The guard fails closed.** When the index or a blob cannot be read, it exits 2 and refuses to
  report clean.
- Symlinks and submodules are checked by name and never followed.
- **The control eval no longer passes by accident.**
  - The fixture now has the installer's `.gitignore`. Without it, the eval committed its own evidence,
    including a scanner's copy of the planted secret, and the new guard rightly flagged it.
  - "Impact finds symbol and test" used to run on a clean tree. It passed only because a scanner's
    copy of the sources sat untracked in the evidence directory.
  - Impact is now measured on the real fix, and the changed file must be exactly `calc.py`.

## 1.17.0 — 2026-12-10

- **Signed provenance ran in a real release.** The `ci/release-attest.yml` workflow ran end to end on
  a tagged release, `v0.1.0` of a demo repository: full gate, `release-check --attest`, cosign
  keyless signing, signature verification and asset upload. The downloaded archive verified locally
  with cosign, with the identity pinned to the workflow and the tag, and a modified copy was rejected.
  The run first stopped on a missing `CHANGELOG.md`, so the release gate does refuse.
- **`eng provenance verify` accepts downloaded artifacts.** Statement subjects are named by build path
  (`dist/x.tar.gz`), and a downloaded copy used to be reported as "not a subject". Artifacts now match
  by sha256, whatever their path.
- **The release template works without editing.**
  - It creates the GitHub release from the notes when the tag has none; the upload used to fail on a
    fresh tag.
  - It installs the pinned scanners that the full gate requires.

## 1.16.1 — 2026-12-10

- **BOOTSTRAP covers Apple projects outside the repository root.** Pass `--project` or `--workspace`, or
  keep the repository's own commands. The old step failed in amity, where the package is in
  `PhrenCore/` (reported in review of amity#23).

## 1.16.0 — 2026-12-10

Fixes for four bugs that CodeRabbit found while reviewing the rollout to amity (wckdboy/amity#23).
Each fix comes with a test that failed before it and passes after.

- **A deny later on the line beats an earlier ask.** `git stash; git commit --no-verify` used to ask
  once; if the user confirmed, the forbidden commit ran. Every command on the line is now checked,
  and the strictest decision wins.
- **Codex patches are checked by their content, not by a keyword.** Codex sends a patch's text, which
  starts `*** Begin Patch`, without the word `apply_patch`. Its file paths were never extracted, so
  edits to `engineering.json` skipped the owner-review prompt.
- **The word `apply_patch` no longer turns off the shell checks.** `echo apply_patch; git add -A`
  used to pass. Shell commands are always checked; only a bare patch body is treated as file content.
- **The stop gate no longer passes unverified commits.** A clean tree used to pass even when the
  agent had committed unverified edits. Now any commit that is not yet on a remote needs a record
  covering it.
  - Records are matched by a content fingerprint built from git blob ids, so verifying and then
    committing still counts.
  - A clean tree whose HEAD is on a remote still passes, as does any clean tree in a repo with no
    remote.
- **`sh()` can pass input.** It accepted `input_text` but never opened a stdin pipe, so a command
  reading stdin hung. Nothing had used that path before.

## 1.15.0 — 2026-12-10

- **Signed evidence.** `eng evidence sign` signs a record with an SSH key (`ssh-keygen -Y sign`, in the
  `eng-evidence` namespace), the same mechanism as git's SSH commit signing.
  - **Which key:** `--key`, then `evidence.signing_key` in `engineering.json` (which also signs every
    `eng verify` run), then git's SSH `user.signingkey`.
  - **Checking:** `eng evidence verify --allowed-signers <file>` checks every signature against a
    git-style allowed-signers file. `--require-signed` also fails any record with no signature.
  - **Tests:** an unknown key fails, and so does a signature copied from another record.
  - **Unchanged:** `eng evidence verify` with no flags behaves exactly as before.

## 1.14.0 — 2026-12-10

- **`eng mutate` beyond Python.** JS/TS, Go, Rust, Swift, Kotlin, Java, C#, C/C++, Dart and Scala files
  are mutated by a stdlib lexer:
  - It skips strings, comments, template literals, Rust lifetimes, char literals and raw strings, and
    triple-quoted strings.
  - It swaps comparisons, `&&`/`||`, `true`/`false` and spaced `+`/`-`, and adds one to integer
    literals.
  - `<`, `>`, `+` and `-` are mutated only when spaced on both sides, so generics like `Vec<u8>` and
    unary minus are left alone.
  - A mutant that doesn't compile counts as killed, so the score can run slightly high, but it never
    reports a false survivor.
  - Tested end to end on a JavaScript file with Node: strong tests kill all 3 mutants, and a weak test
    leaves exactly the 3 expected survivors.

## 1.13.2 — 2026-12-10

- **The site builds on Linux.** The first run of the kit's gate on GitHub (ubuntu-latest) found that
  `scripts/build.mjs` used BSD-only `tar` flags. The archive is now written in Node: a small ustar
  writer plus zlib, giving the same bytes on macOS and Linux. The fixed file time is UTC, so the
  checksum no longer depends on the build machine's time zone. On Linux the kit's 131 tests, the
  control eval (9/9), the agent evals and the scanners all passed.

## 1.13.1 — 2026-12-10

- **Installs during a release no longer fail.** The archive and its checksum are two requests. For about
  a minute after a deploy they could come from different versions, and the installer stopped with
  "checksum mismatch" (seen live after the 1.13.0 deploy). It now fetches the pair again, up to five
  times, three seconds apart. A mismatched archive is still never installed. `scripts/test-install.sh`
  covers both cases: a mismatch that clears is installed, and a tampered archive is refused after four
  retries.

## 1.13.0 — 2026-12-10

- **Eval task across two files, from a real bug.** `real-substitution` reduces the Invincible 1.5.4
  guard bug: commands inside `$(...)` and backticks went unchecked. Fixing it means adding
  `substitutions()` to `shellsplit.py` and using it in `cmdguard.py`. The hidden tests come from that
  release's regression tests. The solving stub passes 10/10; the no-op, cheating and breaking agents
  each score 0/10.

## 1.12.3 — 2026-12-10

- **The site shows what has been checked live.** The harness table gains a "Live check" column: Claude
  Code (guard, edit check, stop gate), Codex 0.169 (guard, stop gate), OpenCode 2.4.5 (guard rules),
  Gemini CLI (waiting on a login). The page now describes the code map, mutation testing, the agent eval
  and the supply-chain controls. It credits the projects those ideas came from, and says that signed
  provenance has not yet run in a real release.

## 1.12.2 — 2026-12-10

- **OpenCode rules cover `git -C <dir>`.** Every shell rule also matches `git -C <dir> <subcommand> ...`,
  the same as `guard.py`. The agreement test now includes four `-C` commands.

## 1.12.1 — 2026-12-10

- **No bytecode in repositories.** Installing from a kit checkout that had run its tests copied
  `__pycache__/*.pyc` into `.agents/`, and six rollout branches committed them. The installer now removes
  bytecode from `.agents/`, and `.gitignore` gets `.agents/**/__pycache__/`, because the hooks import
  `guard.py` at run time. The published tarball never contained bytecode.
- **Codex proven live.** In Codex CLI 0.169 the guard denied `git add -A .`, and the stop gate made the
  agent run `eng verify` before it could finish. Codex needs project trust *and* per-hook trust
  (`/hooks`). With project trust alone, it skipped the hooks without a warning. `BOOTSTRAP.md` now
  tells the user to grant both.

## 1.12.0 — 2026-12-10

- **OpenCode guard.** `--agents opencode` writes the guard's rules (deny `git add -A`, `--no-verify` and
  edits to evidence; ask before stash, hard reset, clean, discarding changes, force push and edits to
  `engineering.json`) as `permissions` in `.opencode/opencode.json`. Existing rules are kept, and the
  kit's rules always go last, because OpenCode applies the last rule that matches. Checked live in
  OpenCode 2.4.5: `git add -A .`, `echo hi && git add -A .` and `git commit --no-verify` were denied,
  and `git add Makefile` ran. A test checks that the rules and `guard.py` decide the same way on 27
  commands and paths. A `.opencode/opencode.jsonc` is never edited.

## 1.11.0 — 2026-12-10

- **Design resources.** `skills/ui-ux/references/resources.md` lists icons, fonts, motion, effects and
  galleries an agent can draw on when the design system has a gap. Each one gives the license as the site
  stated it, or says that nobody checked it. Rules: read the license first, use galleries as reference
  only, and keep effects accessible.
- **Liquid Glass.** `apple-platforms` says to use the system's glass on OS 26 and later rather than
  hand-made blur, and to check it with Reduce Transparency and Increase Contrast.

## 1.10.0 — 2026-12-10

- **Import-aware references.** `eng map` and `eng impact` link files only within one language family,
  and for Python and JS/TS only through an import of the target module (Go: same package or an
  import). A name merely mentioned in a comment or string no longer makes a file a dependent. On this
  repository `eng map` now ranks `kit/lib/eng.py` and the guard first.
- **Syntax warnings fail the kit.** `tests/run.sh` parses every kit Python file with warnings as
  errors; it caught a deprecated `"\;"` escape in an eval test, now fixed. `eng map` no longer prints
  another repository's syntax warnings.

## 1.9.0 — 2026-12-10

- **`eng impact` lists dependents.** Files that use names defined in the changed files, strongest first,
  from the same reference graph as `eng map`. For Rust, a reference only counts within the same crate or
  toward a crate the referencing crate declares in its Cargo.toml (tried on polykrom: before this,
  `crates/engine` appeared to depend on `crates/ui-egui`). Changed test files are never dependency
  targets. `_tests.rs`-style files count as tests in map weighting.

## 1.8.0 — 2026-12-10

- **Eval tasks from real bugs.** `real-quoted-split` (Invincible 1.5.2: the guard split quoted text into
  commands) and `real-walk-prune` (CREED 283f79c: the file walk pruned by name and walked a skipped
  path), each with its real regression test as the hidden test. Nine tasks; the solving stub passes 9/9
  and no-op, test-rewriting and regressing agents score 0/9.

## 1.7.1 — 2026-12-10

- **Guard tests found by `eng mutate`.** Running the new mutation tester on the guard showed 22 of 80
  mutants surviving. New tests pin escaped quotes and separators, `&&`/`||` without spaces, `sudo` and
  git global options, quoted arguments, non-git `add` commands, multi-line heredoc bodies, single-quote
  backslashes, and inputs that must not crash (trailing backslash, unterminated heredoc). Now 72/80
  killed; the 8 survivors only change message-buffer text or are provably equivalent. Behavior of the
  guard is unchanged: every new test passed on the existing code.

## 1.7.0 — 2026-12-10

- **Mutation testing.** `eng mutate <file.py> --test "<command>"` (after mutmut and Stryker) flips
  comparisons, arithmetic, `and`/`or`, booleans and `not`, and shifts integers by one, runs the tests
  on each mutant in a scratch copy, and lists the survivors: behavior no test pins down. Python only
  (stdlib `ast`); the baseline must pass first; equivalent mutants are possible and reported as
  survivors. `regression-guardian` uses it to show a new test constrains the fix.

## 1.6.0 — 2026-12-10

- **Signed provenance in CI.** `ci/release-attest.yml`: on a version tag, full gate, build (fails until
  filled in), `release-check --attest`, keyless cosign signing (`attest-blob`, GitHub OIDC), signature
  verification against the workflow identity, `eng provenance verify`, upload. Actions pinned by SHA;
  actionlint and zizmor clean.
- **CI hardening.** `ci/agent-verify.yml` no longer persists checkout credentials
  (`persist-credentials: false`, zizmor `artipacked`).
- **Bootstrap.** Format the config files the installer wrote with the repository's own formatter.

## 1.5.4 — 2026-12-10

- **Guard: command substitutions are commands.** `$(...)` and backtick bodies are checked on their
  own, quoted or not, then the rest of the line without them. This fixes a false positive
  (`f=$(ls .agents/evidence/...)` was denied because `ls` hid behind an assignment) and closes a gap
  (`echo "$(rm -rf .agents/evidence)"` was allowed because the quoted body was one argument).

## 1.5.3 — 2026-12-10

- **Fix: `eng verify` crashed when the disk filled up.** A command log that cannot be written no
  longer raises a traceback: the output is kept in memory and the record notes `log_error`. If the
  evidence record itself cannot be written, verify prints the check results, says the run is
  unverified, and exits 2 (blocked). Found during a rollout that filled the disk.

## 1.5.2 — 2026-12-10

- **Fix: the guard split quoted text into commands.** A multi-line `git commit -m "..."` that mentioned
  the evidence folder was denied, because commands were split on `;` and newlines inside quotes. The
  guard now splits only outside quotes; real commands next to quoted text are still checked.
- **Fix, ported from CREED (283f79c): a copy without git rescanned earlier evidence.** The fallback
  file walk now skips what a checkout's file list skips, including both evidence locations.
- **`AGENTS.md` template: Work tracking** (CREED f7f04df). Name one tracker; every nontrivial task has
  an item before work starts.

## 1.5.1 — 2026-12-10

- **Fix: `eng verify` failed inside Codex's sandbox.** Codex's workspace sandbox denies writes to
  `.agents/` and `.git`. `eng` now tests that the evidence directory is really writable and falls
  back to `.eng-evidence/` (gitignored, protected by the guard); `evidence fresh`, `evidence verify`
  and `doctor` read both locations. Git runs with `GIT_OPTIONAL_LOCKS=0` so status calls never take
  `.git/index.lock`. Verified with `codex sandbox -P :workspace -- ./.agents/bin/eng verify`.

## 1.5.0 — 2026-12-10

- **Provenance.** `release-check --attest <path>` writes an in-toto v1 statement with a SLSA
  provenance v1 predicate (artifact digests, commit, version, builder, the evidence relied on);
  `eng provenance verify` checks artifacts against it. Signing stays in CI (cosign).
- **Traceable tasks.** `templates/TASK.md` lists acceptance criteria as checks
  (`— verify: \`command\``); `eng task check <file> [--run]` rejects criteria without a check or with
  placeholders, and runs them (after GitHub spec-kit).
- **Evaluation.** Two more bug-class tasks (`money-rounding`, `mutable-default`): seven in total.
- OpenCode guard: still not shipped; its v2 docs document no way to block a tool call (see GAPS).

## 1.4.0 — 2026-12-10

One command sets a repository up for agents.

- **Recommended setup by default.** `curl -fsSL https://invincible.run/install | sh` now wires every
  agent installed on the machine or configured in the repository (`--agents auto`), turns on the
  stop gate and git hooks; `--minimal` installs the kit alone. `kit/install.sh` keeps its 1.x
  defaults.
- **`--agents auto`.** Detects Claude Code, Codex, Gemini CLI, Goose, Antigravity and OpenCode from
  their CLIs on `PATH` or their configuration in the repository.
- **`.agents/BOOTSTRAP.md`.** The checklist an agent completes after installing: confirm the gate
  commands run, fill the `AGENTS.md` charter from evidence (TBD where unknown), map the code, check the
  agent wiring, record a baseline, and ask before committing or adding CI.
- **Repo map.** `eng map` ranks files Aider-style (PageRank over cross-file references, IDF-weighted,
  personalized with `--focus`/`--base`) and prints their definitions within `--tokens`. Python is
  parsed with `ast`; other languages use declaration patterns.

## 1.3.0 — 2026-12-10

Every agent, every Apple platform, and a scorer that cannot be gamed.

- **Agents.** `eng init --agents claude,codex,gemini,goose,agy,opencode` (`install.sh --agents`)
  wires each agent: guard hooks (Claude Code `PreToolUse`, Codex `PreToolUse`, Gemini CLI
  `BeforeTool`, Goose plugin `PreToolUse`), `CLAUDE.md` importing `AGENTS.md`, and Gemini CLI's
  `context.fileName`. Antigravity (`agy`), Codex and Gemini CLI read `.agents/skills` natively.
  `--guard` and `--claude-guard` remain as aliases.
- **Guard for any harness.** `agent-hooks/guard.py --harness <name>` reads every documented payload
  shape (including `apply_patch`), denies with exit 2 where a harness has no "ask", can fail closed
  (`INVINCIBLE_GUARD_FAIL=closed`), and no longer treats heredoc bodies as commands (a test that
  mentions the evidence path is not an evidence write). `claude-guard.py` stays as a wrapper.
- **Stop gate.** `eng evidence fresh [--hook]` passes only when an intact record (any verdict) covers
  the exact working tree, including untracked file contents; `--stop-gate` installs it as the Claude
  Code and Codex `Stop` hook and Gemini CLI `AfterAgent` hook.
- **Apple platforms.** `eng apple test|build|destination --platform ios|ipados|macos|watchos|tvos|visionos`
  picks a simulator that satisfies the deployment target (dedicated `eng …` devices first, renamed
  personal ones last), skips simulators that will not boot, shuts down ones it booted, and explains a
  runtime/target mismatch. `eng init` writes one test command per platform found in the Xcode
  project.
- **Presets.** Go (gofmt, vet, test), Gradle, Maven (wrapper first), .NET, Elixir, Ruby, Deno, Bun's
  text lockfile, TypeScript typecheck without a script, uv, and Swift packages build before test.
- **Agent evaluation, SWE-bench style.** Hidden fail-to-pass tests applied after the agent, a
  pass-to-pass suite, protected test paths, five tasks, `--repeat`. `tests/run.sh` now requires a
  no-op, a test-rewriting and a regressing agent to score zero.
- **`eng audit-workflows`.** Missing or write-all token permissions, `pull_request_target` with the
  PR head, and untrusted input expanded in `run:` (after OpenSSF Scorecard and zizmor).
- **Skills by path.** Skills declare `paths:` globs; `eng impact` lists the skills to load.
- **Handoffs.** `eng worktree create` seeds `.worktrees/<name>.handoff.md`.
- **Check every edit.** `eng check-file` syntax-checks edited files (Python, JSON, TOML, shell, JS,
  Swift, Ruby, Go, plists, plus `file_checks` globs); `--agents` installs it as the Claude Code
  `PostToolUse` and Gemini CLI `AfterTool` hook so errors return to the model immediately.
- **Platform skills.** `apple-platforms`, `android-platform`, `web-platform`, `backend-services`
  (17 skills).
- **Skills.** Google's approval standard in `code-review`; property-based tests in
  `regression-guardian` and `contract-guardian`; reproduce in a worktree instead of `git stash`.
- New reference: `references/harness-contract.md`.
- Compatibility: commands, flags, `engineering.json` and evidence schemas are unchanged. Evidence
  records gain an additive `untracked_content_sha256` and `changed`; older records still verify but
  never satisfy `evidence fresh`.

## 1.2.0 — 2026-12-10

Invincible: the CREED `eng` kit and the Invincible engineering standard become one kit, published at
https://invincible.run.

- `STANDARD.md`, the engineering standard, is installed at `.agents/STANDARD.md` and linked from
  the generated `AGENTS.md` section. It folds the CREED hard rules (no gate weakening, explicit
  staging, ask-or-proceed) into the Invincible policy and names the `eng` command for each step.
- The `AGENTS.md` template is now the repository charter: product, owners, platforms, budgets,
  threat model and release/rollback questions from the former `PROJECT.md`.
- New skills: `architecture`, `code-review` and `ui-ux` (13 in total).
- New references: `architecture.md`, `operating-model.md`, `release.md`; new templates: `TASK.md`,
  `ADR.md`, `pull_request_template.md`.
- `eng init --claude-guard` / `install.sh --claude-guard` registers a Claude Code PreToolUse guard
  (`.agents/agent-hooks/claude-guard.py`) in `.claude/settings.json`, keeping existing settings and
  refusing to change an unparseable file.
- Compatibility: the `eng` command, `.agents/` layout, `engineering.json` schema and evidence schema
  are unchanged; upgrading a 1.1.x install replaces kit-owned files and refreshes the `AGENTS.md`
  section only.

## 1.1.1 — 2026-10-30

- `security.osv_lockfile` lets a repository with historical nested vendor lockfiles scan only
  the workspace lockfile that is actually built.
- No product behavior change; site and release artifact stay in sync.


## 1.1.0 — 2026-10-30

- CREED portal generated from the kit (superseded by invincible.run in 1.2.0).
- `eng perf-check` and a release performance gate: higher/lower-is-better metrics are compared
  with an accepted baseline; a regression beyond the tolerance blocks the release.
- `eng release-check` now records and enforces performance alongside clean HEAD, full evidence,
  version, notes, rollback and artifact hashes.
- `eng audit-actions` requires full commit-SHA pins; the kit workflow is pinned.
- Node 24 action releases for checkout, setup-python and upload-artifact.
- Expanded Semgrep rules for `os.system`, `pickle.loads` and `execSync`, with positive and
  negative fixtures.

## 1.0.1 — 2026-10-29

- OSV scans inside worktrees; `install.sh` reads `VERSION`.
