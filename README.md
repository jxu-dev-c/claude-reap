# claude-reap

Closes coding-agent sessions you forgot about — **Claude Code**, **Codex CLI**
and **Antigravity CLI (`agy`)** — so each one stops holding memory (and, for old
codex builds, burning CPU), without touching sessions that are still doing
something.

A LaunchAgent runs `claude-reap check` every 10 minutes and closes a session
only when **all** of these hold:

| Check | Why |
| --- | --- |
| Live interactive process whose start time matches what was recorded | never signal a reused pid |
| Not mid-turn | `busy`, `shell`, waiting-for-approval and unknown states are never touched |
| No activity for 3 h (see below) | an unsent draft or a tab you're looking at counts as activity |
| Child processes used < 2 s CPU per 10 min since the last run | protects builds and test runs that outlive a turn |
| Seen reapable on two runs, ≥ 5 min apart, and re-checked right before acting | no one-off misreads |
| Not on the keep-list, and not hosting another live session | |

## How each agent is read

| | Claude Code | Codex CLI | agy |
| --- | --- | --- | --- |
| Discovery | session registry `<config-dir>/sessions/<pid>.json` in `~/.claude` and `~/.claude-profiles/*` | interactive `codex` processes (`codex`, `codex resume`, `codex fork`, `codex "<prompt>"`) that have a terminal; `exec`, `app-server`, `mcp-server`… are ignored | interactive `agy` processes with a terminal; `-p/--print`, `acp`, `remote-control`… are ignored |
| Conversation | registry `sessionId` / `jobId` | rollout in `~/.codex/sessions`, matched by working dir + creation time (see below) | `presence/<conversation>.lock` the process holds open |
| Mid-turn | registry `status` must be `idle` | an open turn (`task_started` without `task_complete`/`turn_aborted`) in its own rollout | (no turn state on disk; covered by output/CPU below) |
| Activity | status changes, terminal input | terminal input, writes to matching rollouts | terminal input **and output**, conversation DB writes, agy's own CPU |
| How it is closed | `SIGTERM` (bg: `claude stop <jobId>`) | `SIGTERM`, then claude-reap resets the terminal modes codex leaves on, prints a resume line and has the shell redraw its prompt | `SIGTERM` (agy restores the terminal itself), then a resume line |

**Codex matching.** Codex keeps no pid→thread registry, so a rollout written by
the TUI (`originator` `codex-tui`; exec and Desktop rollouts are skipped) in the
same working directory, after the process started, is attributed to it. If the
rollout was created within 30 min of that process starting and no other codex in
that directory started in between, it is that session's own thread: it supplies
the resume id and the mid-turn check. Any other rollout counts as activity for
every candidate, so an ambiguous match can only keep a session alive. A thread
started later with `/new` in a busy directory therefore gets the resume hint
`codex resume` (pick it from the list).

Nothing ever gets `SIGKILL`; a session that doesn't exit within 20 s is left
alone and logged. A suspended job (Ctrl-Z) gets `SIGCONT` after the `SIGTERM` so
it can exit, and nothing is written to its terminal.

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
`CLAUDE_REAP_CPU_SECS` (2), `CLAUDE_REAP_CONFIRM_SECS` (300),
`CLAUDE_REAP_AGENTS` (`claude,codex,agy`; drop one to stop managing it),
`CLAUDE_REAP_CODEX_HOMES` (extra codex homes besides `~/.codex`). For the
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

Use the command from the log line (also printed in the codex/agy terminal):

- Claude: `cd ~/Documents/NRG && claude --resume <session-id>`, or
  `claude attach <jobId>` for background sessions.
- Codex: `cd <dir> && codex resume <thread-id>` (or `codex resume` to pick).
- agy: `cd <dir> && agy --conversation <conversation-id>`.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```
