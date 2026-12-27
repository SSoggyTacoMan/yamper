#!/bin/zsh -l
# Double-click this on a Mac to start a Yamper that looks, listens and talks. See docs/WEBSITE.md.
cd "${0:A:h}/site" && [ -d node_modules ] || npm ci
npm run sim
