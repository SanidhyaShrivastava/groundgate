#!/usr/bin/env bash
# Secret scanner for this repo. Prints paths/counts only, never secret values.
#
#   scripts/scan_secrets.sh            scan the working tree + full git history
#   scripts/scan_secrets.sh --staged   scan only what is staged for commit (used by the pre-commit hook)
#
# Two checks:
#  1. EXACT VALUES of your local secrets (read at scan time from the files/env vars they live in, outside the repo):
#     ~/.config/serper/key, ~/.config/scrapedo/token, ~/.config/groundgate/searxng.env, AWS env vars / ~/.aws,
#     and the gh CLI tokens. Values are held in a private temp file and deleted on exit.
#  2. PATTERNS for common credential formats (AWS keys, GitHub tokens, private keys, bearer tokens, .env files).
# Exit code 1 if anything is found.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2
mode="${1:-all}"
T=$(mktemp -d); chmod 700 "$T"; trap 'rm -rf "$T"' EXIT
umask 077; : > "$T/raw"
add_file() { [ -f "$1" ] && { tr -d '\r' < "$1" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' >> "$T/raw"; echo >> "$T/raw"; }; }
add_file "$HOME/.config/serper/key"
add_file "$HOME/.config/scrapedo/token"
[ -f "$HOME/.config/groundgate/searxng.env" ] && sed -n 's/^SEARXNG_SECRET=//p' "$HOME/.config/groundgate/searxng.env" >> "$T/raw"
for v in AWS_BEARER_TOKEN_BEDROCK AWS_SECRET_ACCESS_KEY AWS_ACCESS_KEY_ID AWS_SESSION_TOKEN SERPER_API_KEY; do
  [ -n "${!v:-}" ] && printf '%s\n' "${!v}" >> "$T/raw"
done
[ -f "$HOME/.aws/credentials" ] && sed -nE 's/^[[:space:]]*aws_(secret_access_key|access_key_id|session_token)[[:space:]]*=[[:space:]]*//p' "$HOME/.aws/credentials" >> "$T/raw"
command -v gh >/dev/null && for u in $(gh auth status 2>/dev/null | sed -n 's/.*account \([^ ]*\).*/\1/p'); do
  gh auth token -h github.com -u "$u" 2>/dev/null >> "$T/raw"; echo >> "$T/raw"; done
awk 'length($0) >= 16' "$T/raw" | sort -u > "$T/vals"

PATTERNS='AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9]{32,}|(api[_-]?key|secret|token|password)["'"'"' ]*[:=]["'"'"' ]*[A-Za-z0-9/+_-]{24,}'
G="/usr/bin/grep"   # system grep (some shells alias grep to other tools)
found=0
if [ "$mode" = "--staged" ]; then
  git diff --cached -U0 --no-color > "$T/diff"
  if [ -s "$T/vals" ] && LC_ALL=C $G -qF -f "$T/vals" "$T/diff"; then echo "BLOCKED: staged changes contain the exact value of one of your secrets."; found=1; fi
  if LC_ALL=C $G -E '^\+' "$T/diff" | LC_ALL=C $G -qE "$PATTERNS"; then echo "BLOCKED: staged changes match a credential pattern:"; \
     LC_ALL=C $G -nE '^\+' "$T/diff" | LC_ALL=C $G -E "$PATTERNS" | cut -c1-12 | sed 's/^/  line starts: /'; found=1; fi
  if git diff --cached --name-only | LC_ALL=C $G -qE '(^|/)\.env($|\.)|\.pem$|\.key$|(^|/)id_rsa'; then echo "BLOCKED: a secret-looking file is staged:"; \
     git diff --cached --name-only | LC_ALL=C $G -E '(^|/)\.env($|\.)|\.pem$|\.key$|(^|/)id_rsa' | sed 's/^/  /'; found=1; fi
else
  echo "secret values checked: $(wc -l < "$T/vals" | tr -d ' ') (not shown)"
  hits=$(LC_ALL=C $G -rlF -f "$T/vals" --exclude-dir=.venv --exclude-dir=.git . 2>/dev/null)
  [ -n "$hits" ] && { echo "FOUND secret values in files:"; echo "$hits" | sed 's/^/  /'; found=1; }
  pat=$(git ls-files -z | xargs -0 LC_ALL=C $G -lE "$PATTERNS" 2>/dev/null)
  [ -n "$pat" ] && { echo "credential-like patterns in tracked files:"; echo "$pat" | sed 's/^/  /'; found=1; }
  h=$(git log -p --all | LC_ALL=C $G -cF -f "$T/vals"); hp=$(git log -p --all | LC_ALL=C $G -E '^\+' | LC_ALL=C $G -cE "$PATTERNS")
  echo "git history: exact-value matches=$h, pattern matches=$hp"
  [ "$h" != "0" ] || [ "$hp" != "0" ] && found=1
fi
[ "$found" = 0 ] && echo "OK: no secrets found ($mode)"
exit "$found"
