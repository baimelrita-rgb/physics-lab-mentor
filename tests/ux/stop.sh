#!/usr/bin/env bash
S=${UX_STATE_ROOT:-/tmp/lab-ux}/state-$1
kill $(cat $S/agent.pid) $(cat $S/server.pid) 2>/dev/null; echo stopped $1
