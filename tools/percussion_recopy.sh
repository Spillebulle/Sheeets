#!/usr/bin/env bash
# A copy of a percussion work folder for reading again with another evidence
# model: Audiveris's readings and Copisteria's cached detections are kept,
# Copisteria's readings (first/xml, again/xml) and the finished files are not.
#   tools/percussion_recopy.sh work/dev45-base work/dev45-new
set -e
from="$1"; to="$2"
mkdir -p "$to"
for piece in "$from"/*/; do
  name=$(basename "$piece")
  [ -f "$piece/truth.musicxml" ] || continue
  mkdir -p "$to/$name"
  cp "$piece"/truth.* "$to/$name"/ 2>/dev/null || true
  for pages in "$piece"/pages-*; do [ -d "$pages" ] && cp -r "$pages" "$to/$name"/; done
  for two in "$piece"/two-*/; do
    tag=$(basename "$two")
    mkdir -p "$to/$name/$tag"
    [ -d "$two/second" ] && cp -r "$two/second" "$to/$name/$tag"/
    for reading in first again; do
      [ -d "$two/$reading/pages" ] || continue
      mkdir -p "$to/$name/$tag/$reading"
      cp -r "$two/$reading/pages" "$to/$name/$tag/$reading"/
    done
  done
done
