#!/bin/sh
# Push to GitHub. The deploy key lives in /workspace/.keys so it survives environment rebuilds;
# ssh refuses a key that others can read, and this filesystem pins modes at 755, so the key is
# copied to /tmp (where chmod works) before use.
set -e
cp /workspace/.keys/belegbuch_deploy /tmp/bk_key
chmod 600 /tmp/bk_key
cd /workspace/belegbuch
GIT_SSH_COMMAND="ssh -i /tmp/bk_key -o StrictHostKeyChecking=accept-new -p 443" \
  git push git@ssh.github.com:session-rhythm/belegbuch.git HEAD:refs/heads/main "$@"
