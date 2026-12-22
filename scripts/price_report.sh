#!/bin/bash
# =============================================================================
# scripts/price_report.sh — daily price fetch + "what to buy" e-mail on macOS.
# Sourced by prod.sh after scripts/backup_schedule.sh. Bash 3.2 compatible.
#
#   ./prod.sh schedule-prices daily [HH:MM]  Mon-Fri (default 18:00, after the
#                                            markets close)
#   ./prod.sh schedule-prices status | test | off
#   ./prod.sh report-email setup             save the Gmail address + app
#                                            password in macOS Keychain
#   ./prod.sh report-email test | status | off
#
# The job runs `prod.sh prices-scheduled`, which:
#   - skips (and logs) when Docker, the prod database or the app is not
#     running: it never starts prod by itself;
#   - fetches prices, 52-week highs and EPS (same as 🔄 Fetch Live Prices);
#   - e-mails the report only on days with a buy signal, when report-email
#     is set up; otherwise it writes the report to the log only.
#
# E-mail security: the address and app password live ONLY in the macOS
# Keychain item $REPORT_KEYCHAIN_SERVICE (not in .env, the repo or Docker).
# They are piped on stdin straight from `security` to the job, so they never
# appear in a command line, an environment variable or the log. Revoke the
# app password at https://myaccount.google.com/apppasswords at any time.
# =============================================================================

PRICES_LABEL="local.personal-finance.prices"
PRICES_PLIST="$HOME/Library/LaunchAgents/$PRICES_LABEL.plist"
PRICES_LOG="$HOME/Library/Logs/personal_finance_prices.log"
REPORT_KEYCHAIN_SERVICE="personal-finance-report-email"

_rep_mac() {
    [[ "$(uname -s)" == "Darwin" ]] || _bk_die "This uses macOS launchd and Keychain."
}

# The Gmail address saved with the app password ("" when not set up).
_rep_address() {
    security find-generic-password -s "$REPORT_KEYCHAIN_SERVICE" 2>/dev/null \
        | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p' || true
}

_rep_running() { "${DC[@]}" ps -q "$1" 2>/dev/null | grep -q .; }

# Run the job in the app container; with e-mail set up, pipe the address and
# the app password (from Keychain) on stdin. Extra arguments go to the job.
_rep_run_job() {
    local address
    address="$(_rep_address)"
    if [[ -z "$address" ]]; then
        "${DC[@]}" exec -T app python -m jobs.daily_report "$@" </dev/null
        return
    fi
    { printf '%s\n' "$address"
      security find-generic-password -s "$REPORT_KEYCHAIN_SERVICE" -w
    } | "${DC[@]}" exec -T app python -m jobs.daily_report --send "$@"
}

# The job itself (run by launchd, or by `schedule-prices test`).
prices_scheduled_run() {
    echo "=== $(date '+%Y-%m-%d %H:%M:%S') daily prices + report"
    local rc=0
    _sched_docker_check || rc=$?
    if [[ $rc -eq 2 ]]; then
        echo "Skipped: Docker did not answer within 30 seconds (it may be frozen)."
        _sched_notify "Price report skipped: Docker is not responding."
        return 0
    elif [[ $rc -ne 0 ]]; then
        echo "Skipped: Docker is not running."
        return 0
    fi
    if ! _rep_running db || ! _rep_running app; then
        echo "Skipped: the prod app is not running (./prod.sh up starts it)."
        return 0
    fi
    [[ -n "$(_rep_address)" ]] || echo "(report-email not set up: report in this log only)"
    if _rep_run_job; then
        return 0
    fi
    echo "FAILED: the daily price job did not complete."
    _sched_notify "Daily price report FAILED. See ~/Library/Logs/personal_finance_prices.log"
    return 1
}

price_schedule() {
    _rep_mac
    local mode="${1:-status}" at="${2:-18:00}" domain="gui/$(id -u)"
    case "$mode" in
        daily)
            [[ "$at" =~ ^([01][0-9]|2[0-3]):([0-5][0-9])$ ]] || _bk_die "Time must be HH:MM (24h), e.g. 18:00"
            local hour=$((10#${at%:*})) minute=$((10#${at#*:})) day days=""
            for day in 1 2 3 4 5; do
                days="$days        <dict><key>Weekday</key><integer>$day</integer><key>Hour</key><integer>$hour</integer><key>Minute</key><integer>$minute</integer></dict>
"
            done
            mkdir -p "$(dirname "$PRICES_PLIST")" "$(dirname "$PRICES_LOG")"
            cat > "$PRICES_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$PRICES_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$(_sched_xml "$SCRIPT_DIR/prod.sh")</string>
        <string>prices-scheduled</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
    <key>StartCalendarInterval</key>
    <array>
$days    </array>
    <key>StandardOutPath</key><string>$(_sched_xml "$PRICES_LOG")</string>
    <key>StandardErrorPath</key><string>$(_sched_xml "$PRICES_LOG")</string>
    <key>ProcessType</key><string>Background</string>
</dict>
</plist>
PLIST
            plutil -lint "$PRICES_PLIST" >/dev/null || _bk_die "Generated plist is invalid: $PRICES_PLIST"
            launchctl bootout "$domain/$PRICES_LABEL" >/dev/null 2>&1 || true
            launchctl bootstrap "$domain" "$PRICES_PLIST" || _bk_die "launchctl could not load $PRICES_PLIST"
            echo "Daily prices + report: Monday to Friday at $at."
            echo "  Log: $PRICES_LOG"
            [[ -n "$(_rep_address)" ]] || echo "  E-mail is not set up yet: ./prod.sh report-email setup"
            echo "Run ./prod.sh schedule-prices test now to check that it works."
            ;;
        test)
            [[ -f "$PRICES_PLIST" ]] || _bk_die "Not scheduled. Run ./prod.sh schedule-prices daily first."
            echo "Running the daily job once (same way launchd runs it)..."
            launchctl kickstart -k "$domain/$PRICES_LABEL" || _bk_die "launchctl kickstart failed"
            local i
            for i in $(seq 1 180); do
                sleep 1
                launchctl print "$domain/$PRICES_LABEL" 2>/dev/null | grep -q "state = running" || break
            done
            echo "--- last lines of $PRICES_LOG"
            tail -n 30 "$PRICES_LOG" 2>/dev/null || echo "(no log yet)"
            ;;
        status)
            if [[ ! -f "$PRICES_PLIST" ]]; then
                echo "Not scheduled. Turn it on with: ./prod.sh schedule-prices daily"
            else
                echo "Installed: $PRICES_PLIST"
                launchctl print "$domain/$PRICES_LABEL" 2>/dev/null \
                    | grep -E "^\s*(state|runs|last exit code) =" || echo "  (not loaded: run ./prod.sh schedule-prices daily again)"
            fi
            local address
            address="$(_rep_address)"
            echo "E-mail: ${address:+set up for $address}${address:-not set up (./prod.sh report-email setup)}"
            echo "--- last lines of $PRICES_LOG"
            tail -n 15 "$PRICES_LOG" 2>/dev/null || echo "(no runs yet)"
            ;;
        off)
            launchctl bootout "$domain/$PRICES_LABEL" >/dev/null 2>&1 || true
            rm -f -- "$PRICES_PLIST"
            echo "Daily prices + report turned off. The e-mail setup in Keychain is kept"
            echo "(remove it with ./prod.sh report-email off)."
            ;;
        *)
            _bk_die "Usage: ./prod.sh schedule-prices daily [HH:MM] | status | test | off"
            ;;
    esac
}

report_email() {
    _rep_mac
    case "${1:-status}" in
        setup)
            echo "Daily report e-mail: from your Gmail address to itself."
            echo "1. Turn on 2-Step Verification for the Google account."
            echo "2. Make an app password at https://myaccount.google.com/apppasswords"
            echo "   (name it e.g. 'Finance app'). Google shows 16 letters once."
            echo "It is saved only in macOS Keychain, never in a file of this project."
            local address
            read -r -p "Gmail address: " address
            [[ "$address" == *@* ]] || _bk_die "That is not an e-mail address."
            security delete-generic-password -s "$REPORT_KEYCHAIN_SERVICE" >/dev/null 2>&1 || true
            echo "Paste the app password (it is not shown while you type):"
            # -w as the last option: `security` prompts for the password itself,
            # so it never passes through this script, a variable or the history.
            security add-generic-password -s "$REPORT_KEYCHAIN_SERVICE" -a "$address" \
                -l "Finance app daily report (Gmail app password)" -w \
                || _bk_die "Could not save it in Keychain."
            echo "Saved in Keychain as '$REPORT_KEYCHAIN_SERVICE'."
            echo "Next: ./prod.sh report-email test   (sends one e-mail now)"
            ;;
        test)
            [[ -n "$(_rep_address)" ]] || _bk_die "Not set up. Run ./prod.sh report-email setup first."
            _rep_running app || _bk_die "The prod app is not running (./prod.sh up)."
            _rep_run_job --no-fetch --test-email
            ;;
        status)
            local address
            address="$(_rep_address)"
            echo "E-mail: ${address:+set up for $address}${address:-not set up (./prod.sh report-email setup)}"
            ;;
        off)
            security delete-generic-password -s "$REPORT_KEYCHAIN_SERVICE" >/dev/null 2>&1 || true
            echo "E-mail setup removed from Keychain. Also revoke the app password at"
            echo "https://myaccount.google.com/apppasswords if you no longer use it."
            ;;
        *)
            _bk_die "Usage: ./prod.sh report-email setup | test | status | off"
            ;;
    esac
}
