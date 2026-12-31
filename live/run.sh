#!/usr/bin/env bash
# Every 30 minutes, predict from the recorder's newest snapshot and commit the
# result before the buses arrive. Usage: run.sh MAIN_CLONE BRANCH_CLONE MINUTES
set -uo pipefail
main=$(realpath "$1"); here=$(realpath "$2"); deadline=$(( $(date +%s) + $3 * 60 )); fails=0
work=$(mktemp -d)
curl -sSfL --retry 5 -A "Mozilla/5.0" -o "$work/gtfs.zip" https://muni-gtfs.apps.sfmta.com/data/muni_gtfs-current.zip || { echo "::error::could not get the SFMTA timetable"; exit 1; }
xz -dkc "$here/live/model.pkl.xz" > "$work/model.pkl"
while [ "$(date +%s)" -lt "$deadline" ]; do
  # snapshots are filed by UTC date; a Pacific day spans two of them
  d1=$(TZ=America/Los_Angeles date +%F); d2=$(date -d "$d1 +1 day" +%F)
  git -C "$main" sparse-checkout set --no-cone "/snapshots/$d1/" "/snapshots/$d2/"
  git -C "$main" fetch -q --depth=1 --filter=blob:none origin main && git -C "$main" reset -q --hard FETCH_HEAD
  # newest snapshot on a half hour, if fresh
  at=""
  for f in $(ls "$main/snapshots/$d1"/*[0-9]Z.csv.gz "$main/snapshots/$d2"/*[0-9]Z.csv.gz 2>/dev/null | tail -3); do
    day=$(basename "$(dirname "$f")"); t=$(basename "$f" Z.csv.gz)
    [ $(( 10#${t:2:2} / 5 % 6 )) -eq 0 ] || continue
    ts=$(date -u -d "$day ${t:0:2}:${t:2:2}:${t:4:2}" +%s)
    if [ $(( $(date +%s) - ts )) -lt 600 ] && ! grep -qx "$ts" "$work/done" 2>/dev/null; then at=$ts; fi
  done
  if [ -n "$at" ]; then
    echo "$at" >> "$work/done"
    dirs=(); for d in "$d1" "$d2"; do [ -d "$main/snapshots/$d" ] && dirs+=("$main/snapshots/$d"); done
    if python "$here/live/predict.py" --snapshots "${dirs[@]}" --timetable "$work/gtfs.zip" --model "$work/model.pkl" --out "$here/predictions" --at "$at"; then
      fails=0
      git -C "$here" add --sparse predictions && git -C "$here" commit -q -m "predictions from $(date -u -d "@$at" +%FT%TZ)"
      for attempt in 1 2 3; do git -C "$here" push -q origin HEAD:predictions && break; sleep 5; done
    else
      fails=$((fails + 1)); echo "::warning::prediction failed"; [ "$fails" -ge 4 ] && { echo "::error::four failures in a row"; exit 1; }
    fi
  fi
  sleep 30
done
