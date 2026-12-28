#!/bin/bash
# Makes macOS start Content Desk at login, and again if it stops.
#   autostart.sh on        also after moving this folder
#   autostart.sh on --commit   the same, and it commits and pushes your priorities and blasts by itself
#   autostart.sh off
#   autostart.sh restart   after a change to the app
#   autostart.sh status
set -e
name=local.content-desk
plist="$HOME/Library/LaunchAgents/$name.plist"
log="$HOME/Library/Logs/content-desk.log"
job="gui/$(id -u)/$name"
commit=""; [ "$2" = --commit ] && commit="<string>--commit</string>"
tools=""   # where this shell finds them: at login, macOS doesn't know about nvm and the like
for x in uv node gh claude; do p="$(command -v $x)" && tools="$tools$(dirname "$p"):"; done || true
here="$(cd "$(dirname "$0")" && pwd)"
url=http://127.0.0.1:8765

running() { curl -sf -m 2 -o /dev/null "$url/api/health"; }
wait_for() {
  for _ in $(seq 90); do running && { echo "Content Desk is running: $url"; return; }; sleep 1; done
  echo "It didn't start. See $log"; exit 1
}

case "$1" in
  on)
    launchctl bootout "$job" 2>/dev/null && sleep 2 || true
    if running; then echo "Something already runs at $url. Stop it first"; exit 1; fi
    mkdir -p "$(dirname "$plist")"
    cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$name</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$here/run.sh</string><string>--no-open</string>$commit</array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$tools/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict>
</plist>
PLIST
    plutil -lint -s "$plist"
    launchctl bootstrap "gui/$(id -u)" "$plist"
    wait_for ;;
  off)
    launchctl bootout "$job" 2>/dev/null || true
    rm -f "$plist"
    echo "Content Desk no longer starts by itself" ;;
  restart)
    launchctl kickstart -k "$job"
    sleep 2
    wait_for ;;
  status)
    launchctl print "$job" 2>/dev/null | grep -E '^[[:space:]](state|pid|runs|last exit code) ' || echo "Not set to start at login"
    if running; then echo "Answers at $url"; else echo "Doesn't answer at $url"; fi ;;
  *) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 1 ;;
esac
