#!/bin/bash
# =============================================================================
# scripts/savings_email.sh — monthly savings report by e-mail on macOS.
# Sourced by prod.sh after scripts/price_report.sh (uses its Gmail address and
# app password: ./prod.sh report-email setup). Bash 3.2 compatible.
#
#   ./prod.sh savings-email setup                   choose the PDF password
#   ./prod.sh savings-email send                    send one now
#   ./prod.sh savings-email schedule [DAY] [HH:MM]  monthly (default: 1 09:00)
#   ./prod.sh savings-email unschedule | status
#   ./prod.sh savings-email off                     schedule + password removed
#
# The job looks every day at HH:MM and sends once a month, on the first day
# from DAY on when the Mac, Docker and the prod app are running. A Mac that
# was off on DAY therefore only delays the report. It never starts prod.
#
# Security: amounts, fund and account names are only inside the attached PDF,
# AES-256 encrypted in the app container's memory (no PDF is written to disk).
# The PDF password lives only in the Keychain item $SAVINGS_KEYCHAIN_SERVICE
# and is piped on stdin, never in a command line, a variable or the log.
# Without a password nothing is sent.
# =============================================================================

SAVINGS_LABEL="local.personal-finance.savings-email"
SAVINGS_PLIST="$HOME/Library/LaunchAgents/$SAVINGS_LABEL.plist"
SAVINGS_LOG="$HOME/Library/Logs/personal_finance_savings_email.log"
SAVINGS_KEYCHAIN_SERVICE="personal-finance-savings-pdf"
# Holds only the last month sent, e.g. 2026-12.
SAVINGS_SENT_FILE="$HOME/Library/Application Support/personal_finance/savings_email_last_sent"

_sav_has_password() {
    security find-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" >/dev/null 2>&1
}

_sav_require_setup() {
    [[ -n "$(_rep_address)" ]] || _bk_die "Gmail is not set up. Run ./prod.sh report-email setup first."
    _sav_has_password || _bk_die "No PDF password yet. Run ./prod.sh savings-email setup first."
}

# Runs the job in the app container.
_sav_job() {
    "${DC[@]}" exec -T app python -m jobs.savings_report "$@"
}

# Build and send; the three secrets go to the job on stdin, one per line.
_sav_send() {
    { _rep_address
      security find-generic-password -s "$REPORT_KEYCHAIN_SERVICE" -w
      security find-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" -w
    } | _sav_job --send --date "$(date +%Y-%m-%d)" \
        || return 1
    mkdir -p "$(dirname "$SAVINGS_SENT_FILE")"
    date +%Y-%m > "$SAVINGS_SENT_FILE"
}

# The job itself (run every day by launchd).
savings_email_scheduled_run() {
    local day="${SAVINGS_DAY:-1}"
    [[ "$(cat "$SAVINGS_SENT_FILE" 2>/dev/null || true)" != "$(date +%Y-%m)" ]] || return 0
    ((10#$(date +%d) >= day)) || return 0
    echo "=== $(date '+%Y-%m-%d %H:%M:%S') monthly savings e-mail"
    local rc=0
    _sched_docker_check || rc=$?
    if [[ $rc -ne 0 ]]; then
        echo "Not sent: Docker is not running or not answering. Trying again tomorrow."
        return 0
    fi
    if ! _rep_running db || ! _rep_running app; then
        echo "Not sent: the prod app is not running (./prod.sh up starts it). Trying again tomorrow."
        return 0
    fi
    if [[ -z "$(_rep_address)" ]] || ! _sav_has_password; then
        echo "Not sent: run ./prod.sh report-email setup and ./prod.sh savings-email setup."
    elif _sav_send; then
        return 0
    fi
    _sched_notify "Monthly savings e-mail was NOT sent. See ~/Library/Logs/personal_finance_savings_email.log"
    return 1
}

_sav_schedule() {
    local day="$1" at="$2" domain="gui/$(id -u)"
    [[ "$day" =~ ^([1-9]|1[0-9]|2[0-8])$ ]] || _bk_die "Day must be 1 to 28, e.g. ./prod.sh savings-email schedule 1 09:00"
    [[ "$at" =~ ^([01][0-9]|2[0-3]):([0-5][0-9])$ ]] || _bk_die "Time must be HH:MM (24h), e.g. 09:00"
    _sav_require_setup
    mkdir -p "$(dirname "$SAVINGS_PLIST")" "$(dirname "$SAVINGS_LOG")"
    cat > "$SAVINGS_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$SAVINGS_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$(_sched_xml "$SCRIPT_DIR/prod.sh")</string>
        <string>savings-email-scheduled</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>SAVINGS_DAY</key><string>$day</string>
    </dict>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>$((10#${at%:*}))</integer>
        <key>Minute</key><integer>$((10#${at#*:}))</integer>
    </dict>
    <key>StandardOutPath</key><string>$(_sched_xml "$SAVINGS_LOG")</string>
    <key>StandardErrorPath</key><string>$(_sched_xml "$SAVINGS_LOG")</string>
    <key>ProcessType</key><string>Background</string>
</dict>
</plist>
PLIST
    plutil -lint "$SAVINGS_PLIST" >/dev/null || _bk_die "Generated plist is invalid: $SAVINGS_PLIST"
    launchctl bootout "$domain/$SAVINGS_LABEL" >/dev/null 2>&1 || true
    launchctl bootstrap "$domain" "$SAVINGS_PLIST" || _bk_die "launchctl could not load $SAVINGS_PLIST"
    echo "Savings e-mail: once a month, from day $day at $at. If the Mac or the app is"
    echo "off that day, it goes out at $at on the next day they are running."
    echo "  Last sent for: $(cat "$SAVINGS_SENT_FILE" 2>/dev/null || echo "no month yet")"
    echo "  Log: $SAVINGS_LOG"
}

_sav_unschedule() {
    launchctl bootout "gui/$(id -u)/$SAVINGS_LABEL" >/dev/null 2>&1 || true
    rm -f -- "$SAVINGS_PLIST"
}

savings_email() {
    _rep_mac
    case "${1:-status}" in
        setup)
            [[ -n "$(_rep_address)" ]] || _bk_die "Gmail is not set up. Run ./prod.sh report-email setup first."
            _rep_running app || _bk_die "The prod app is not running (./prod.sh up)."
            echo "Choose the password that opens the PDF: at least 12 characters, plain"
            echo "letters, digits and symbols. A few random words work well. Do not reuse"
            echo "your Gmail password. Save it in your phone's password manager too: it is"
            echo "never e-mailed, and an old PDF can't be opened without it."
            security delete-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" >/dev/null 2>&1 || true
            # -w last: `security` asks for it itself (twice, not shown).
            security add-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" -a "savings-pdf" \
                -l "Finance app savings report (PDF password)" -w \
                || _bk_die "Could not save it in Keychain."
            if ! security find-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" -w \
                | _sav_job --check-password; then
                security delete-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" >/dev/null 2>&1 || true
                _bk_die "Password not saved. Run ./prod.sh savings-email setup again."
            fi
            echo "Saved in Keychain as '$SAVINGS_KEYCHAIN_SERVICE'."
            echo "Next: ./prod.sh savings-email send       (one e-mail now: open it on your phone)"
            echo "Then: ./prod.sh savings-email schedule   (every month)"
            ;;
        send)
            _sav_require_setup
            _rep_running app || _bk_die "The prod app is not running (./prod.sh up)."
            _sav_send
            ;;
        schedule)
            _sav_schedule "${2:-1}" "${3:-09:00}"
            ;;
        unschedule)
            _sav_unschedule
            echo "Monthly savings e-mail turned off. The PDF password stays in Keychain"
            echo "(./prod.sh savings-email off removes it too)."
            ;;
        status)
            local address
            address="$(_rep_address)"
            echo "Gmail:        ${address:-not set up (./prod.sh report-email setup)}"
            if _sav_has_password; then echo "PDF password: saved in Keychain"
            else echo "PDF password: not set (./prod.sh savings-email setup)"; fi
            if [[ -f "$SAVINGS_PLIST" ]]; then
                echo "Schedule:     from day $(sed -n 's/.*<key>SAVINGS_DAY<\/key><string>\([0-9]*\)<.*/\1/p' "$SAVINGS_PLIST") of each month"
            else echo "Schedule:     off (./prod.sh savings-email schedule)"; fi
            echo "Last sent:    $(cat "$SAVINGS_SENT_FILE" 2>/dev/null || echo "never")"
            echo "--- last lines of $SAVINGS_LOG"
            tail -n 15 "$SAVINGS_LOG" 2>/dev/null || echo "(no runs yet)"
            ;;
        off)
            _sav_unschedule
            security delete-generic-password -s "$SAVINGS_KEYCHAIN_SERVICE" >/dev/null 2>&1 || true
            echo "Schedule and PDF password removed. PDFs already e-mailed still open with"
            echo "the old password: keep it, or delete those e-mails."
            ;;
        *)
            _bk_die "Usage: ./prod.sh savings-email setup | send | schedule [DAY] [HH:MM] | unschedule | status | off"
            ;;
    esac
}
