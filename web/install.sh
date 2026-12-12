#!/bin/sh
# Install or upgrade the Invincible kit in a repository:
#
#   curl -fsSL https://invincible.run/install | sh                      # recommended setup
#   curl -fsSL https://invincible.run/install | sh -s -- --minimal      # kit only, nothing wired
#   curl -fsSL https://invincible.run/install | sh -s -- --target ../app --agents claude,codex --ci
#
# With no --agents and no --minimal, the recommended setup is applied: --agents auto (every agent CLI
# installed here or configured in the repository), --stop-gate and --hooks.
#
#   --target <dir>   repository to install into (default: the current directory)
#   --minimal        install the kit only: no agent hooks, no git hooks
#   --hooks          set core.hooksPath to .agents/hooks (pre-commit guard, pre-push fast gate)
#   --ci             add .github/workflows/agent-verify.yml if absent
#   --agents <list>  integrate agents: claude,codex,gemini,goose,cursor,agy,opencode or auto (comma-separated)
#   --guard <list>   same as --agents
#   --stop-gate      with --guard: agents cannot finish until evidence covers their changes
#   --claude-guard   same as --guard claude
#   --force          overwrite kit-owned config (never AGENTS.md content or guard-allow.txt)
#
# The kit is downloaded with its SHA-256 and checked before anything is written. Both come from
# the same origin, so the check catches corruption and truncation, not a compromised server; to
# review first, download https://invincible.run/invincible-kit.tar.gz and run its install.sh.
# Needs sh, curl or wget, tar, python3 and git. Writes only inside the target repository.
set -eu

BASE=${INVINCIBLE_BASE:-https://invincible.run}
TARGET=.
PASS=""
MINIMAL=0
CHOSE_AGENTS=0
CHOSE_HOOKS=0

fail() { echo "invincible: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --target) [ $# -ge 2 ] || fail "--target needs a directory"; TARGET=$2; shift 2 ;;
    --minimal) MINIMAL=1; shift ;;
    --hooks) CHOSE_HOOKS=1; PASS="$PASS $1"; shift ;;
    --claude-guard) CHOSE_AGENTS=1; PASS="$PASS $1"; shift ;;
    --ci|--stop-gate|--force) PASS="$PASS $1"; shift ;;
    --agents|--guard)
      [ $# -ge 2 ] || fail "$1 needs a list such as claude,codex,gemini"
      case "$2" in *[!a-z,]*|'') fail "$1 takes agent names: claude,codex,gemini,goose,cursor,agy,opencode" ;; esac
      CHOSE_AGENTS=1; PASS="$PASS --agents $2"; shift 2 ;;
    -h|--help) echo "usage: sh -s -- [--target <dir>] [--minimal] [--hooks] [--ci] [--agents <list>|auto] [--stop-gate] [--force]"; exit 0 ;;
    *) fail "unknown argument: $1" ;;
  esac
done

if [ "$MINIMAL" = 0 ] && [ "$CHOSE_AGENTS" = 0 ]; then
  PASS="$PASS --agents auto --stop-gate"
  [ "$CHOSE_HOOKS" = 1 ] || PASS="$PASS --hooks"
fi

[ -d "$TARGET" ] || fail "no such directory: $TARGET"
for tool in tar python3 git; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is required"
done

if command -v curl >/dev/null 2>&1; then
  fetch() { curl -fsSL --proto '=https' --tlsv1.2 -o "$2" "$1"; }
elif command -v wget >/dev/null 2>&1; then
  fetch() { wget -q -O "$2" "$1"; }
else
  fail "curl or wget is required"
fi

if command -v sha256sum >/dev/null 2>&1; then
  sha256() { sha256sum "$1" | cut -d' ' -f1; }
elif command -v shasum >/dev/null 2>&1; then
  sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }
else
  fail "sha256sum or shasum is required"
fi

TMP=$(mktemp -d "${TMPDIR:-/tmp}/invincible.XXXXXX")
trap 'rm -rf "$TMP"' EXIT INT TERM

# The archive and its checksum are two requests. For a minute after a release they can come from
# different versions, so a mismatch is fetched again a few times. A mismatched archive is never used.
attempt=1
while :; do
  fetch "$BASE/invincible-kit.tar.gz" "$TMP/kit.tar.gz" || fail "download failed: $BASE/invincible-kit.tar.gz"
  fetch "$BASE/invincible-kit.tar.gz.sha256" "$TMP/kit.sha256" || fail "download failed: checksum"
  expected=$(cut -d' ' -f1 < "$TMP/kit.sha256")
  actual=$(sha256 "$TMP/kit.tar.gz")
  [ -n "$expected" ] && [ "$expected" = "$actual" ] && break
  [ "$attempt" -lt "${INVINCIBLE_FETCH_ATTEMPTS:-5}" ] || fail "checksum mismatch (expected $expected, got $actual); nothing was installed"
  echo "invincible: archive and checksum differ (a release may be rolling out); retrying" >&2
  attempt=$((attempt + 1))
  sleep "${INVINCIBLE_RETRY_DELAY:-3}"
done

tar -xzf "$TMP/kit.tar.gz" -C "$TMP"
[ -f "$TMP/invincible-kit/install.sh" ] || fail "archive has no invincible-kit/install.sh"

# shellcheck disable=SC2086
sh "$TMP/invincible-kit/install.sh" --target "$TARGET" $PASS
