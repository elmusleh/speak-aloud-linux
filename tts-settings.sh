#!/bin/bash
# Backwards-compatible shim: older shortcuts/scripts call `tts-settings.sh`.
# The real launcher is now `tts-settings` (matches the .desktop Exec basename so
# process monitors associate the running settings process with Speak a Loud).
exec "$(dirname "${BASH_SOURCE[0]}")/tts-settings" "$@"
