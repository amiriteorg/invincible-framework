<img src="web/assets/apple-touch-icon.png" width="48" height="48" alt="">

# Invincible

The engineering standard and control kit for coding agents, published at **https://invincible.run**.

```sh
curl -fsSL https://invincible.run/install | sh               # recommended: wires every agent found, stop gate, git hooks
curl -fsSL https://invincible.run/install | sh -s -- --minimal  # the kit alone
```

It installs into `.agents/`: the standard every agent follows (`STANDARD.md`), the `eng` CLI
(detect, impact, verify, security, guard, worktree, evidence, apple, audit-workflows,
release-check, check-file), 17 task skills (including Apple, Android, web and backend), guard and stop-gate hooks for Claude Code, Codex, Gemini CLI and
Goose, a guard hook for Cursor, permission rules for OpenCode (Antigravity reads it natively), and a pinned CI workflow. Python 3.11+ and git
are the only runtime. Other harnesses implement [`kit/references/harness-contract.md`](kit/references/harness-contract.md).

In Claude Code, the skills also come as a plugin, with `/invincible:install` to add the kit to a
repository:

```
/plugin marketplace add amiriteorg/invincible-framework
/plugin install invincible@invincible
```

Gemini CLI: `gemini extensions install https://github.com/amiriteorg/invincible-framework`. Codex:
`codex plugin marketplace add amiriteorg/invincible-framework`, then `codex plugin add invincible@invincible`. Other agents
can take the skills alone with `npx skills add amiriteorg/invincible-framework`.

Releases are signed: each `v*` tag's GitHub release carries the kit archive, an in-toto/SLSA
provenance statement and its Sigstore bundle (`cosign verify-blob-attestation`; see
[`kit/references/release.md`](kit/references/release.md)).

To set up a repository through an agent, give it: *Install Invincible in this repository: run
`curl -fsSL https://invincible.run/install | sh`, then follow `.agents/BOOTSTRAP.md` and report what you
verified.*

Invincible combines the CREED `eng` kit (1.1.1) with the agentic engineering standard; see
[`kit/CHANGELOG.md`](kit/CHANGELOG.md). What it does not verify is listed in
[`kit/docs/GAPS.md`](kit/docs/GAPS.md).

## Working on this repository

```sh
npm test         # kit tests + control evals + site build + offline installer tests
npm run dev      # build, then serve locally with wrangler
npm run deploy   # build, test the installer, deploy to invincible.run (production)
```

`kit/` is the source of truth; `site/` is generated. Agents: read [`AGENTS.md`](AGENTS.md).

The Geist and Archivo fonts are under the SIL Open Font License (`web/assets/fonts/OFL.txt`).
