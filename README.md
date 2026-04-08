# git-agent-rebase

Cleanly manage agent work sessions. No more 17-garbage-commit agent PRs.

## Install
```bash
cp agent-rebase.py /usr/local/bin/git-agent-rebase
chmod +x /usr/local/bin/git-agent-rebase
```

## Usage
```bash
git-agent-rebase session              # List agent sessions
git-agent-rebase squash <start>       # Squash agent commits into one
git-agent-rebase discard <start>      # Remove agent commits (destructive)
git-agent-rebase split <commit>       # Split multi-file commit per-file
git-agent-rebase sign <start>         # Add captain signoff
git-agent-rebase summary              # Agent work summary
```

Superinstance & Lucineer (DiGennaro et al.)

---

<i>Built with [Cocapn](https://github.com/Lucineer/cocapn-ai) — the open-source agent runtime.</i>
<i>Part of the [Lucineer fleet](https://github.com/Lucineer)</i>

