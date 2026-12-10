#!/bin/sh
# Tests web/install.sh against the built site/ without the network: a stub `curl` on PATH serves
# files from site/. Run after `node scripts/build.mjs`.
set -eu
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
SITE="$ROOT/site"
[ -f "$SITE/invincible-kit.tar.gz" ] || { echo "test-install: build the site first" >&2; exit 2; }

WORK=$(mktemp -d "${TMPDIR:-/tmp}/invincible-test.XXXXXX")
trap 'rm -rf "$WORK"' EXIT INT TERM

mkdir -p "$WORK/bin" "$WORK/serve"
cp -R "$SITE/." "$WORK/serve/"
cat > "$WORK/bin/curl" <<EOF
#!/bin/sh
# Stub: curl -fsSL ... -o <dest> <url>; maps https://test.invalid/<path> to $WORK/serve/<path>.
dest=""; url=""
while [ \$# -gt 0 ]; do
  case "\$1" in
    -o) dest=\$2; shift 2 ;;
    --proto|--tlsv1.2) [ "\$1" = --proto ] && shift; shift ;;
    -*) shift ;;
    *) url=\$1; shift ;;
  esac
done
path=\${url#https://test.invalid/}
[ -f "$WORK/serve/\$path" ] || exit 22
cp "$WORK/serve/\$path" "\$dest"
EOF
chmod +x "$WORK/bin/curl"

fail() { echo "FAIL: $*" >&2; exit 1; }
newrepo() {
  repo="$WORK/$1"
  mkdir -p "$repo"
  git -C "$repo" init -q
  printf 'check:\n\t@true\n' > "$repo/Makefile"
}
install() {
  PATH="$WORK/bin:$PATH" INVINCIBLE_BASE=https://test.invalid sh "$SITE/install" "$@"
}

echo "== installs into a fresh repository"
newrepo fresh
install --target "$WORK/fresh" > "$WORK/fresh.log" 2>&1 || { cat "$WORK/fresh.log"; fail "install exited nonzero"; }
for f in .agents/bin/eng .agents/STANDARD.md .agents/engineering.json .agents/skills/code-review/SKILL.md AGENTS.md; do
  [ -e "$WORK/fresh/$f" ] || fail "missing $f"
done
grep -q "eng:begin" "$WORK/fresh/AGENTS.md" || fail "AGENTS.md has no engineering section"
[ "$(cat "$WORK/fresh/.agents/VERSION")" = "$(cat "$ROOT/kit/VERSION")" ] || fail "installed VERSION differs from kit"
"$WORK/fresh/.agents/bin/eng" --root "$WORK/fresh" doctor > /dev/null || fail "eng doctor failed after install"
echo "ok"

echo "== default is the recommended setup; --minimal wires nothing"
[ "$(git -C "$WORK/fresh" config --get core.hooksPath)" = ".agents/hooks" ] || fail "default did not enable git hooks"
grep -q "auto-detected agents" "$WORK/fresh.log" || { cat "$WORK/fresh.log"; fail "default did not auto-detect agents"; }
[ -f "$WORK/fresh/.agents/BOOTSTRAP.md" ] || fail "BOOTSTRAP.md missing"
newrepo minimal
install --target "$WORK/minimal" --minimal > "$WORK/minimal.log" 2>&1 || { cat "$WORK/minimal.log"; fail "--minimal failed"; }
[ -z "$(git -C "$WORK/minimal" config --get core.hooksPath || true)" ] || fail "--minimal enabled git hooks"
grep -q "auto-detected" "$WORK/minimal.log" && fail "--minimal wired agents"
echo "ok"

echo "== refuses a tampered archive and writes nothing"
newrepo tampered
printf 'tampered' >> "$WORK/serve/invincible-kit.tar.gz"
if INVINCIBLE_RETRY_DELAY=0 install --target "$WORK/tampered" > "$WORK/tampered.log" 2>&1; then fail "tampered archive was installed"; fi
grep -q "checksum mismatch" "$WORK/tampered.log" || { cat "$WORK/tampered.log"; fail "no checksum error"; }
[ "$(grep -c retrying "$WORK/tampered.log")" = 4 ] || { cat "$WORK/tampered.log"; fail "expected 4 retries before giving up"; }
[ ! -e "$WORK/tampered/.agents" ] || fail "tampered install wrote .agents/"
echo "ok"

echo "== retries a mismatch that clears (a release rolling out)"
newrepo rolling
( sleep 1; cp "$SITE/invincible-kit.tar.gz" "$WORK/serve/invincible-kit.tar.gz" ) &
INVINCIBLE_RETRY_DELAY=2 install --target "$WORK/rolling" > "$WORK/rolling.log" 2>&1 || { cat "$WORK/rolling.log"; fail "install did not recover after the archive matched"; }
wait
grep -q retrying "$WORK/rolling.log" || { cat "$WORK/rolling.log"; fail "first attempt should have seen the mismatch"; }
[ -f "$WORK/rolling/.agents/VERSION" ] || fail "rolling install wrote nothing"
echo "ok"

echo "== passes flags through"
newrepo flags
install --target "$WORK/flags" --hooks --claude-guard > "$WORK/flags.log" 2>&1 || { cat "$WORK/flags.log"; fail "install with flags failed"; }
[ "$(git -C "$WORK/flags" config --get core.hooksPath)" = ".agents/hooks" ] || fail "--hooks not applied"
grep -q "claude-guard.py" "$WORK/flags/.claude/settings.json" || fail "--claude-guard not applied"
echo "ok"

echo "== wires agents with the stop gate"
newrepo agents
install --target "$WORK/agents" --agents claude,codex,gemini --stop-gate > "$WORK/agents.log" 2>&1 || { cat "$WORK/agents.log"; fail "install --agents failed"; }
grep -q "evidence fresh --hook" "$WORK/agents/.codex/hooks.json" || fail "codex stop gate missing"
grep -q "AfterAgent" "$WORK/agents/.gemini/settings.json" || fail "gemini stop gate missing"
grep -q "@AGENTS.md" "$WORK/agents/CLAUDE.md" || fail "CLAUDE.md does not import AGENTS.md"
if install --target "$WORK/agents" --agents 'claude;rm' > /dev/null 2>&1; then fail "unsafe --agents value accepted"; fi
echo "ok"

echo "== rejects unknown arguments"
if install --target "$WORK/flags" --nope > /dev/null 2>&1; then fail "unknown argument accepted"; fi
echo "ok"

echo "install tests passed"
