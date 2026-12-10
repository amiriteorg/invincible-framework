#!/bin/sh
# After a deploy: wait until every address invincible.run resolves to serves this build's archive
# and checksum, then run the live one-line installer into a scratch repository and its fast gate.
# Exits nonzero if the edges never converge or the live install fails.
set -eu
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
HOST=${INVINCIBLE_HOST:-invincible.run}
want=$(cut -d' ' -f1 < "$ROOT/site/invincible-kit.tar.gz.sha256")
WORK=$(mktemp -d "${TMPDIR:-/tmp}/invincible-live.XXXXXX")
trap 'rm -rf "$WORK"' EXIT INT TERM

addrs=$(dig +short "$HOST" A @1.1.1.1 | grep -E '^[0-9.]+$' || true)
[ -n "$addrs" ] || { echo "verify-live: $HOST does not resolve" >&2; exit 1; }

sha_of() { shasum -a 256 "$1" | cut -d' ' -f1; }
converged() {
  for ip in $addrs; do
    curl -fsS --resolve "$HOST:443:$ip" -o "$WORK/sum" "https://$HOST/invincible-kit.tar.gz.sha256" || return 1
    [ "$(cut -d' ' -f1 < "$WORK/sum")" = "$want" ] || return 1
    curl -fsS --resolve "$HOST:443:$ip" -o "$WORK/kit.tgz" "https://$HOST/invincible-kit.tar.gz" || return 1
    [ "$(sha_of "$WORK/kit.tgz")" = "$want" ] || return 1
  done
}

i=0
until converged; do
  i=$((i + 1))
  [ "$i" -lt 60 ] || { echo "verify-live: edges did not serve ${want%"${want#????????????}"} within 5 minutes" >&2; exit 1; }
  sleep 5
done
echo "verify-live: all edges ($(echo "$addrs" | tr '\n' ' '| sed 's/ $//')) serve sha256 $(echo "$want" | cut -c1-12)"

mkdir "$WORK/repo"
git -C "$WORK/repo" init -q
printf 'check:\n\t@true\n' > "$WORK/repo/Makefile"
first=$(echo "$addrs" | head -1)
curl -fsSL --resolve "$HOST:443:$first" "https://$HOST/install" \
  | INVINCIBLE_BASE="https://$HOST" sh -s -- --target "$WORK/repo" > "$WORK/install.log" 2>&1 \
  || { cat "$WORK/install.log"; echo "verify-live: live install failed" >&2; exit 1; }
[ "$(cat "$WORK/repo/.agents/VERSION")" = "$(cat "$ROOT/kit/VERSION")" ] || { echo "verify-live: live install has the wrong version" >&2; exit 1; }
"$WORK/repo/.agents/bin/eng" --root "$WORK/repo" verify --profile fast > "$WORK/verify.log" 2>&1 \
  || { cat "$WORK/verify.log"; echo "verify-live: fast gate failed in the live install" >&2; exit 1; }
echo "verify-live: live install of $(cat "$ROOT/kit/VERSION") passes its fast gate"
