#!/bin/bash
# =============================================================================
# scripts/backup_schedule.sh — automatic prod backups on macOS (launchd).
# Sourced by prod.sh after scripts/db_backup.sh. Bash 3.2 compatible.
#
#   ./prod.sh schedule daily [HH:MM]    every day (default 21:00)
#   ./prod.sh schedule weekly [HH:MM]   every Sunday (default 21:00)
#   ./prod.sh schedule status           is it installed, last runs
#   ./prod.sh schedule test             run the scheduled job once, now
#   ./prod.sh schedule off              remove it
#
# The job runs `prod.sh backup-scheduled`, which:
#   - skips (and logs) when Docker or the prod database is not running:
#     it never starts prod by itself;
#   - saves nothing when the data equals the latest backup;
#   - shows a macOS notification when a backup fails.
# If the Mac is asleep at the set time, launchd runs the job when it wakes.
# =============================================================================

SCHEDULE_LABEL="local.personal-finance.backup"
SCHEDULE_PLIST="$HOME/Library/LaunchAgents/$SCHEDULE_LABEL.plist"
# ~/Library/Logs is not a protected folder, so the background job can always write here.
SCHEDULE_LOG="$HOME/Library/Logs/personal_finance_backup.log"

_sched_notify() {
    osascript -e "display notification \"$1\" with title \"Finance app backup\"" >/dev/null 2>&1 || true
}

_sched_xml() { # escape a value for the plist
    local s="$1"
    s="${s//&/&amp;}"; s="${s//</&lt;}"; s="${s//>/&gt;}"
    printf '%s' "$s"
}

# 0 = Docker answers, 1 = not running, 2 = no answer within 30 s (frozen).
# macOS has no `timeout` command, so a background job is watched instead.
_sched_docker_check() {
    docker info >/dev/null 2>&1 &
    local pid=$! i
    for i in $(seq 1 30); do
        if ! kill -0 "$pid" 2>/dev/null; then
            wait "$pid" && return 0
            return 1
        fi
        sleep 1
    done
    kill "$pid" 2>/dev/null || true
    return 2
}

# The job itself (run by launchd, or by `schedule test`).
backup_scheduled_run() {
    echo "=== $(date '+%Y-%m-%d %H:%M:%S') scheduled backup"
    local rc=0
    _sched_docker_check || rc=$?
    if [[ $rc -eq 2 ]]; then
        echo "Skipped: Docker did not answer within 30 seconds (it may be frozen). Restart Docker Desktop."
        _sched_notify "Backup skipped: Docker is not responding. Restart Docker Desktop."
        return 0
    elif [[ $rc -ne 0 ]]; then
        echo "Skipped: Docker is not running."
        return 0
    fi
    if ! "${DC[@]}" ps -q db 2>/dev/null | grep -q .; then
        echo "Skipped: the prod database is not running (./prod.sh up starts it)."
        return 0
    fi
    if backup_create scheduled; then
        return 0
    fi
    echo "FAILED: scheduled backup did not complete."
    _sched_notify "Scheduled backup FAILED. See ~/Library/Logs/personal_finance_backup.log"
    return 1
}

backup_schedule() {
    local mode="${1:-status}" at="${2:-21:00}"
    [[ "$(uname -s)" == "Darwin" ]] || _bk_die "Scheduling uses macOS launchd. On Linux, add a cron line that runs: $SCRIPT_DIR/prod.sh backup-scheduled"
    local domain="gui/$(id -u)"

    case "$mode" in
        daily|weekly)
            [[ "$at" =~ ^([01][0-9]|2[0-3]):([0-5][0-9])$ ]] || _bk_die "Time must be HH:MM (24h), e.g. 21:00"
            local hour=$((10#${at%:*})) minute=$((10#${at#*:})) weekday=""
            [[ "$mode" == "weekly" ]] && weekday="        <key>Weekday</key><integer>0</integer>"
            backup_resolve_dir
            mkdir -p "$(dirname "$SCHEDULE_PLIST")" "$(dirname "$SCHEDULE_LOG")"
            cat > "$SCHEDULE_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$SCHEDULE_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$(_sched_xml "$SCRIPT_DIR/prod.sh")</string>
        <string>backup-scheduled</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>BACKUP_DIR</key><string>$(_sched_xml "$BACKUP_DIR")</string>
    </dict>
    <key>StartCalendarInterval</key>
    <dict>
$weekday
        <key>Hour</key><integer>$hour</integer>
        <key>Minute</key><integer>$minute</integer>
    </dict>
    <key>StandardOutPath</key><string>$(_sched_xml "$SCHEDULE_LOG")</string>
    <key>StandardErrorPath</key><string>$(_sched_xml "$SCHEDULE_LOG")</string>
    <key>ProcessType</key><string>Background</string>
</dict>
</plist>
PLIST
            plutil -lint "$SCHEDULE_PLIST" >/dev/null || _bk_die "Generated plist is invalid: $SCHEDULE_PLIST"
            launchctl bootout "$domain/$SCHEDULE_LABEL" >/dev/null 2>&1 || true
            launchctl bootstrap "$domain" "$SCHEDULE_PLIST" || _bk_die "launchctl could not load $SCHEDULE_PLIST"
            if [[ "$mode" == "weekly" ]]; then
                echo "Scheduled backup: every Sunday at $at."
            else
                echo "Scheduled backup: every day at $at."
            fi
            echo "  Backups go to: $BACKUP_DIR"
            echo "  Log:           $SCHEDULE_LOG"
            echo "Run ./prod.sh schedule test now to check that it works."
            ;;
        test)
            [[ -f "$SCHEDULE_PLIST" ]] || _bk_die "No schedule installed. Run ./prod.sh schedule daily first."
            echo "Running the scheduled job once (same way launchd runs it)..."
            launchctl kickstart -k "$domain/$SCHEDULE_LABEL" || _bk_die "launchctl kickstart failed"
            local i
            for i in $(seq 1 120); do
                sleep 1
                launchctl print "$domain/$SCHEDULE_LABEL" 2>/dev/null | grep -q "state = running" || break
            done
            echo "--- last lines of $SCHEDULE_LOG"
            tail -n 20 "$SCHEDULE_LOG" 2>/dev/null || echo "(no log yet)"
            if tail -n 20 "$SCHEDULE_LOG" 2>/dev/null | grep -q "Operation not permitted"; then
                echo ""
                echo "macOS blocked the background job from a protected folder (Desktop, Documents"
                echo "or an external disk). Either move BACKUP_DIR to e.g. ~/personal_finance_backups,"
                echo "or allow /bin/bash in System Settings > Privacy & Security > Full Disk Access."
            fi
            ;;
        status)
            if [[ ! -f "$SCHEDULE_PLIST" ]]; then
                echo "No scheduled backup installed. Turn it on with: ./prod.sh schedule daily"
                return 0
            fi
            echo "Installed: $SCHEDULE_PLIST"
            launchctl print "$domain/$SCHEDULE_LABEL" 2>/dev/null \
                | grep -E "^\s*(state|runs|last exit code) =" || echo "  (not loaded: run ./prod.sh schedule daily again)"
            echo "--- last lines of $SCHEDULE_LOG"
            tail -n 15 "$SCHEDULE_LOG" 2>/dev/null || echo "(no runs yet)"
            ;;
        off)
            launchctl bootout "$domain/$SCHEDULE_LABEL" >/dev/null 2>&1 || true
            if [[ -f "$SCHEDULE_PLIST" ]]; then
                rm -f -- "$SCHEDULE_PLIST"
            fi
            echo "Scheduled backup turned off. Existing backups are untouched."
            ;;
        *)
            _bk_die "Usage: ./prod.sh schedule daily|weekly [HH:MM] | status | test | off"
            ;;
    esac
}
