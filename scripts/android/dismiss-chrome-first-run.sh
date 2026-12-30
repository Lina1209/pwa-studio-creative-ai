#!/usr/bin/env bash
set -euo pipefail

# Dismiss only the known Chrome first-run "Use without an account" action.
for attempt in $(seq 1 8); do
  adb shell uiautomator dump /sdcard/chrome-window.xml >/dev/null 2>&1 || true
  tree="$(adb shell cat /sdcard/chrome-window.xml 2>/dev/null | tr -d '\r' || true)"
  echo "--- Chrome first-run accessibility tree (attempt ${attempt}) ---"
  printf '%s\n' "$tree" | head -c 20000
  echo

  coordinates="$(printf '%s' "$tree" | python3 -c '
import re, sys, xml.etree.ElementTree as ET
try:
    root = ET.fromstring(sys.stdin.read())
except ET.ParseError:
    raise SystemExit(0)
for node in root.iter("node"):
    label = " ".join((node.attrib.get("text", ""), node.attrib.get("content-desc", ""))).strip()
    bounds = node.attrib.get("bounds", "")
    if node.attrib.get("clickable") == "true" and (
        "without an account" in label.lower() or
        node.attrib.get("resource-id", "").endswith("signin_fre_dismiss_button")
    ):
        match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
        if match:
            x1, y1, x2, y2 = map(int, match.groups())
            print((x1 + x2) // 2, (y1 + y2) // 2)
            break
')"

  if [[ -n "$coordinates" ]]; then
    read -r x y <<< "$coordinates"
    echo "Dismissing Chrome first-run with accessibility target at $x,$y"
    adb shell input tap "$x" "$y"
    sleep 3
  else
    if [[ "$tree" == *"fre_pager"* ]]; then
      echo "Chrome first-run is still loading; retrying accessibility scan."
      sleep 2
      continue
    fi
    echo "No known Chrome first-run action found; leaving the current screen unchanged."
    break
  fi

  if ! adb shell uiautomator dump /sdcard/chrome-window.xml >/dev/null 2>&1; then
    break
  fi
  if ! adb shell cat /sdcard/chrome-window.xml | grep -q 'signin_fre_dismiss_button\|Use without an account'; then
    echo "Chrome first-run screen dismissed."
    break
  fi
done
