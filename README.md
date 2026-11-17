# claude-reap

Closes Claude Code sessions you forgot about, so each one stops holding
350–550 MB, without touching sessions that are still doing something.

A LaunchAgent runs `claude-reap check` every 10 minutes. It reads the session
registry Claude Code maintains at `<config-dir>/sessions/<pid>.json` (in
`~/.claude` and every `~/.claude-profiles/*`) and closes a session only when
**all** of these hold:

| Check | Why |
| --- | --- |
| Registry pid is alive, is `claude`, and its start time matches `procStart` | never signal a reused pid |
| `status` is exactly `idle` | `busy`, `shell` (background shell running) and unknown states are never touched |
| No activity for 3 h: status change or terminal input (tty atime) | an unsent draft or a tab you're looking at counts as activity |
| Child processes used < 2 s CPU per 10 min since the last run | protects builds and test runs that outlive a turn |
| Seen reapable on two runs, ≥ 5 min apart, and re-checked right before acting | no one-off misreads |
| Not on the keep-list, and not hosting another live session (transient `claude daemon`) | |
| Background sessions: job `state.json` is `done` with nothing in flight | |

How it stops a session:
- **Interactive:** `SIGTERM`. Claude exits cleanly and prints its resume hint in that terminal. It never sends `SIGKILL`; a session that doesn't exit within 20 s is left alone and logged.
- **Background:** `claude stop <jobId>`.

Every reap is logged with a ready-to-paste resume command, and you get a macOS
notification.

## Commands

```bash
claude-reap status               # every session, idle time, memory, and verdict (read-only)
claude-reap check                # what launchd runs; obeys `mode`
claude-reap check --dry-run      # log what would happen
claude-reap keep <pid|name>      # exempt a session until it exits
claude-reap unkeep <pid|name>
claude-reap mode [live|dry-run]  # default action of `check` (starts as dry-run)
```

Tunables (environment variables): `CLAUDE_REAP_IDLE_HOURS` (default 3),
`CLAUDE_REAP_CPU_SECS` (2), `CLAUDE_REAP_CONFIRM_SECS` (300). For the
LaunchAgent, put them under `EnvironmentVariables` in the plist, or pass
`--idle-hours` when running by hand.

## Install

```bash
./install.sh               # copies to ~/.local/bin, loads com.jasonxu.claude-reap
claude-reap mode live      # after you've watched the dry-run log for a while
./install.sh --uninstall
```

`install.sh` copies the script because launchd jobs can't read `~/Documents`.
Re-run it after editing `bin/claude-reap`.

- Log: `~/Library/Logs/claude-reap.log`
- State (CPU samples, keep-list, mode): `~/.local/state/claude-reap/`

## Resuming a reaped session

Use the command from the log line, e.g.
`cd ~/Documents/NRG && claude --resume <session-id>`, or `claude attach <jobId>`
for background sessions. You can also find it in `claude --resume`'s picker.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```
