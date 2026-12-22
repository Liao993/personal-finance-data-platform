#!/bin/bash
# =============================================================================
# finance_menu.command — double-click in Finder to open a numbered menu for
# the common prod.sh / dev.sh tasks. Works the same from Terminal:
#   ./finance_menu.command
# Every action calls prod.sh or dev.sh, so all their safety checks still apply
# (restore asks you to type `restore`, deploy backs up first, and so on).
# =============================================================================
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1
PROD="$DIR/prod.sh"
DEV="$DIR/dev.sh"

# Ctrl+C stops the running action (e.g. logs) and comes back to the menu.
trap 'echo' INT

pause() {
    echo
    read -r -p "Press Enter to go back to the menu..." _ || true
}

run() { # run a command, say clearly if it failed
    echo
    echo ">>> $*"
    echo
    if "$@"; then
        echo
        echo "Done."
    else
        echo
        echo "That did not finish successfully (see the messages above)."
    fi
}

docker_ready() {
    if docker info >/dev/null 2>&1; then
        return 0
    fi
    echo
    echo "Docker is not running. Open Docker Desktop, wait for \"Engine running\", then try again."
    return 1
}

menu_schedule() {
    echo
    echo "Automatic backups"
    echo "  1) Status and recent runs"
    echo "  2) Turn on: every day at 21:00"
    echo "  3) Turn on: every Sunday at 21:00"
    echo "  4) Run one now (test)"
    echo "  5) Turn off"
    echo "  0) Back"
    local c
    read -r -p "Choose: " c || return
    case "$c" in
        1) run "$PROD" schedule status ;;
        2) run "$PROD" schedule daily 21:00 ;;
        3) run "$PROD" schedule weekly 21:00 ;;
        4) run "$PROD" schedule test ;;
        5) run "$PROD" schedule off ;;
        *) return ;;
    esac
}

menu_restore() {
    docker_ready || return
    echo
    "$PROD" backups || return
    echo
    echo "Restore replaces data in the PROD database. A safety backup is taken first,"
    echo "and you will still be asked to type 'restore' to confirm."
    local set tables
    read -r -p "Backup to restore (Enter = latest, or a name like 2026-12-04_210000): " set || return
    read -r -p "Only some tables? (Enter = whole database, or e.g. etf_prices): " tables || return
    set="${set:-latest}"
    if [[ -n "$tables" ]]; then
        run "$PROD" restore "$set" --tables "$tables"
    else
        run "$PROD" restore "$set"
    fi
}

show_disk() {
    echo
    echo "Mac disk:"
    df -h /System/Volumes/Data 2>/dev/null || df -h "$HOME"
    if docker_ready; then
        echo
        echo "Docker:"
        docker system df
    fi
}

docker_cleanup() {
    docker_ready || return
    echo
    echo "Removes Docker's build cache and dangling (untagged) images."
    echo "It never removes volumes, so your databases are not touched."
    local ok
    read -r -p "Continue? (y/n): " ok || return
    [[ "$ok" == "y" || "$ok" == "Y" ]] || { echo "Cancelled."; return; }
    run docker builder prune -af
    run docker image prune -f
    docker system df
}

while true; do
    clear 2>/dev/null || true
    cat <<'MENU'
==================== Finance app ====================
 PRODUCTION (your real data)
   1) Start the app
   2) Stop the app
   3) Open the app in the browser   (localhost:8501)
   4) Back up now
   5) List backups
   6) Copy latest backup to second drive
   7) Update to the latest code      (backs up first)
   8) Restore from a backup...
   9) Automatic backups...
  10) Database migration status     (applied / pending)

 DEVELOPMENT (fake data)
  11) Start dev
  12) Stop dev
  13) Open dev app in the browser   (localhost:8502)
  14) Rebuild dev database from scratch (migrations + fake data)

 MAINTENANCE
  21) Disk space (Mac and Docker)
  22) Docker cleanup (safe: cache only)
  23) Show prod app logs            (Ctrl+C to stop)

   0) Quit
=====================================================
MENU
    read -r -p "Choose a number: " choice || exit 0
    case "$choice" in
        1)  docker_ready && run "$PROD" up ;;
        2)  docker_ready && run "$PROD" down ;;
        3)  open "http://localhost:8501" ;;
        4)  docker_ready && run "$PROD" dump ;;
        5)  run "$PROD" backups ;;
        6)  run "$PROD" backup-copy ;;
        7)  docker_ready && run "$PROD" deploy ;;
        8)  menu_restore ;;
        9)  menu_schedule ;;
        10) docker_ready && run "$PROD" migrate-status ;;
        11) docker_ready && run "$DEV" up ;;
        12) docker_ready && run "$DEV" down ;;
        13) open "http://localhost:8502" ;;
        14) docker_ready && run "$DEV" restart ;;
        21) show_disk ;;
        22) docker_cleanup ;;
        23) docker_ready && "$PROD" logs app ;;
        0|q|Q) echo "Bye."; exit 0 ;;
        *)  echo "Unknown choice: $choice" ;;
    esac
    pause
done
