#!/bin/bash
# Installs pi_agent.py and print_queue.py to run persistently on the Pi via the `pi` user's
# crontab — no systemd/sudo needed (this account has no passwordless sudo).
# Run this ON the Pi, printer idle, after scp'ing scripts/pi_agent.py, print_queue.py, approval.py and nuvem/fatiar.py to
# ~/vsoller3d/. Public keys of who can approve a print go in ~/.vsoller3d_approvers, one per line (see approval.py).
#
# REQUIRES ~/.vsoller3d_agent.env to already exist (chmod 600), containing:
#   OCTOPRINT_API_KEY=...
#   VSOLLER_3D_API_KEY=...
#   HA_WEBHOOK_LIGHT=...   (print_queue.py)
#   HA_WEBHOOK_POWER=...   (print_queue.py)
# Never put real key values in this script or in pi_agent.py — both are
# committed to a public repo.
set -euo pipefail
command -v openssl >/dev/null || { echo "openssl is missing, approvals cannot be checked" >&2; exit 1; }

AGENT_DIR="$HOME/vsoller3d"
ENV_FILE="$HOME/.vsoller3d_agent.env"

if [ ! -f "$ENV_FILE" ]; then
  echo "Missing $ENV_FILE, create it first (chmod 600), see the header of this script." >&2
  exit 1
fi
chmod 600 "$ENV_FILE" "$AGENT_DIR"/*.py

# drops only the lines that start our scripts; others (like the one that trims vsoller3d_agent.log) stay
CRON="$(crontab -l 2>/dev/null | grep -v "python3 $AGENT_DIR/\(pi_agent\|print_queue\)\.py" || true)"

# script name | pid file | log file
for SPEC in "pi_agent.py|.vsoller3d_agent.pid|vsoller3d_agent.log" "print_queue.py|.vsoller3d_queue.pid|vsoller3d_queue.log"; do
  IFS='|' read -r SCRIPT PID LOG <<< "$SPEC"
  PIDFILE="$HOME/$PID"
  RUN="nohup python3 $AGENT_DIR/$SCRIPT >> $HOME/$LOG 2>&1 & echo \$! > $PIDFILE"
  CRON="$CRON
@reboot sleep 20 && cd $AGENT_DIR && $RUN
* * * * * kill -0 \$(cat $PIDFILE 2>/dev/null) 2>/dev/null || (cd $AGENT_DIR && $RUN)"
  # restart, so a new version of the script takes effect
  # (by command line: the pid file may hold the cron wrapper shell, and killing only that leaves the script running)
  pkill -f "^python3 $AGENT_DIR/$SCRIPT" || true
  nohup python3 "$AGENT_DIR/$SCRIPT" >> "$HOME/$LOG" 2>&1 &
  echo $! > "$PIDFILE"
done
printf '%s\n' "$CRON" | crontab -
python3 "$AGENT_DIR/approval.py"  # compare with the code the phone shows at https://3d.vsoller.com.br/ok

sleep 3
for LOG in vsoller3d_agent.log vsoller3d_queue.log; do echo "== $LOG"; tail -3 "$HOME/$LOG"; done
