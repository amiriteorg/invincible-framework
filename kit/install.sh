#!/bin/sh
# Install or upgrade the Invincible kit (the eng CLI, skills, standard and hooks) into a repository.
set -eu

SELF=$(cd -- "$(dirname -- "$0")" && pwd)
TARGET=""
HOOKS=0
CI=0
FORCE=0
CLAUDE_GUARD=0
GUARD=""
STOP_GATE=0

usage() {
  cat <<'EOF'
usage: install.sh --target <repo> [--hooks] [--ci] [--agents <list>] [--stop-gate] [--force]

  --target <repo>  repository to install into (required)
  --hooks          set core.hooksPath to .agents/hooks
  --ci             install the standalone GitHub Actions workflow
  --agents <list>  integrate agents: claude,codex,gemini,goose,cursor,agy,opencode or auto (comma-separated)
  --guard <list>   same as --agents
  --stop-gate      with --guard: agents cannot finish until evidence covers their changes
  --claude-guard   same as --guard claude
  --force          overwrite an existing config and kit-owned config files

The installer never overwrites AGENTS.md content; it appends one marked section.
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --target) [ $# -ge 2 ] || { usage; exit 2; }; TARGET=$2; shift 2 ;;
    --hooks) HOOKS=1; shift ;;
    --ci) CI=1; shift ;;
    --claude-guard) CLAUDE_GUARD=1; shift ;;
    --guard|--agents) [ $# -ge 2 ] || { usage; exit 2; }; GUARD=$2; shift 2 ;;
    --stop-gate) STOP_GATE=1; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

[ -n "$TARGET" ] || { usage; exit 2; }
[ -d "$TARGET" ] || { echo "eng install: no such directory: $TARGET" >&2; exit 2; }
TARGET=$(cd -- "$TARGET" && pwd)

command -v python3 >/dev/null 2>&1 || {
  echo "eng install: python3 is required" >&2
  exit 2
}

mkdir -p "$TARGET/.agents/bin" "$TARGET/.agents/lib" "$TARGET/.agents/skills" \
  "$TARGET/.agents/references" "$TARGET/.agents/config" "$TARGET/.agents/hooks" \
  "$TARGET/.agents/ci" "$TARGET/.agents/templates" "$TARGET/.agents/agent-hooks"

cp "$SELF/bin/eng" "$TARGET/.agents/bin/eng"
cp "$SELF/lib/eng.py" "$TARGET/.agents/lib/eng.py"
chmod 755 "$TARGET/.agents/bin/eng" "$TARGET/.agents/lib/eng.py"

# Kit-owned code and skills are replaced on upgrade; local rules live in
# guard-allow.txt and in repository policy, not in these files.
cp -R "$SELF/skills/." "$TARGET/.agents/skills/"
cp -R "$SELF/references/." "$TARGET/.agents/references/"
cp -R "$SELF/hooks/." "$TARGET/.agents/hooks/"
cp -R "$SELF/ci/." "$TARGET/.agents/ci/"
cp -R "$SELF/templates/." "$TARGET/.agents/templates/"
cp -R "$SELF/agent-hooks/." "$TARGET/.agents/agent-hooks/"
cp "$SELF/STANDARD.md" "$TARGET/.agents/STANDARD.md"
cp "$SELF/BOOTSTRAP.md" "$TARGET/.agents/BOOTSTRAP.md"
chmod 755 "$TARGET/.agents/hooks/"* 2>/dev/null || true
# A kit checkout that has run its tests holds Python bytecode; never ship it into a repository.
find "$TARGET/.agents" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true

for f in semgrep.yml gitleaks.toml guard-allow.txt actions-allow.txt; do
  if [ ! -f "$TARGET/.agents/config/$f" ]; then
    cp "$SELF/configs/$f" "$TARGET/.agents/config/$f"
  elif [ "$FORCE" = 1 ] && [ "$f" != "guard-allow.txt" ]; then
    cp "$SELF/configs/$f" "$TARGET/.agents/config/$f"
  fi
done

# Read the version from the kit instead of hardcoding it here, so an installed
# copy can never report a release it is not.
printf '%s\n' "$(cat "$SELF/VERSION" 2>/dev/null || echo 0.0.0)" > "$TARGET/.agents/VERSION"
cp "$SELF/README.agents.md" "$TARGET/.agents/README.md"

INIT_ARGS=""
[ "$HOOKS" = 1 ] && INIT_ARGS="$INIT_ARGS --hooks"
[ "$CI" = 1 ] && INIT_ARGS="$INIT_ARGS --ci"
[ "$FORCE" = 1 ] && INIT_ARGS="$INIT_ARGS --force"
[ "$CLAUDE_GUARD" = 1 ] && INIT_ARGS="$INIT_ARGS --claude-guard"
[ -n "$GUARD" ] && INIT_ARGS="$INIT_ARGS --agents $GUARD"
[ "$STOP_GATE" = 1 ] && INIT_ARGS="$INIT_ARGS --stop-gate"

# shellcheck disable=SC2086
python3 "$TARGET/.agents/lib/eng.py" --root "$TARGET" init $INIT_ARGS

echo
echo "Invincible $(cat "$TARGET/.agents/VERSION") installed in $TARGET"
echo "  next:  agents, follow .agents/BOOTSTRAP.md to finish setup (gate, charter, map, baseline)"
echo "  fast:  ./.agents/bin/eng verify --profile fast"
echo "  full:  ./.agents/bin/eng verify --profile full"
echo "  map:   ./.agents/bin/eng detect"
echo "  help:  ./.agents/bin/eng --help"
