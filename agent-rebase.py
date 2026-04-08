#!/usr/bin/env python3
"""
git-agent-rebase — Cleanly rebase, edit, squash, discard agent work sessions.
No more 17-garbage-commit agent PRs.

Usage:
  git-agent-rebase session              # List recent agent sessions
  git-agent-rebase squash <start>       # Squash all agent commits from <start> to HEAD
  git-agent-rebase edit <commit>        # Interactive edit of an agent commit
  git-agent-rebase discard <start>      # Remove all agent commits from <start> to HEAD
  git-agent-rebase summary              # Show agent work summary for current branch
  git-agent-rebase split <commit>       # Split a multi-file agent commit into per-file commits
  git-agent-rebase sign <start>         # Add captain signature to agent commits
"""
from __future__ import annotations

import subprocess
import sys
import json
import argparse
import re
from datetime import datetime
from pathlib import Path

AGENT_NAMESPACE = "agentlog"


def git(*args, check=True):
    r = subprocess.run(["git"] + list(args), capture_output=True, text=True, timeout=30)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def get_agent_commits(start=None):
    """Get all commits with agentlog notes from start to HEAD."""
    if start:
        commits = git("log", "--format=%H", f"{start}..HEAD").splitlines()
    else:
        commits = git("log", "--format=%H", "-50").splitlines()

    agent_commits = []
    for c in commits:
        try:
            note = subprocess.run(
                ["git", "notes", "--ref=" + AGENT_NAMESPACE, "show", c],
                capture_output=True, text=True, timeout=10
            )
            if note.returncode == 0:
                data = json.loads(note.stdout)
                if isinstance(data, list):
                    entries = data
                else:
                    entries = [data]
                for e in entries:
                    agent_commits.append({
                        "hash": c,
                        "short": c[:12],
                        "subject": git("log", "-1", "--format=%s", c),
                        "author": git("log", "-1", "--format=%an", c),
                        "date": git("log", "-1", "--format=%ai", c),
                        "agent": e.get("agent", "?"),
                        "summary": e.get("summary", ""),
                        "tools": e.get("tools", []),
                        "tokens": e.get("tokens", 0),
                        "model": e.get("model", ""),
                    })
                    break  # one entry per commit is enough
        except Exception:
            pass
    return agent_commits


def session(args):
    """List recent agent sessions (groups of consecutive agent commits)."""
    commits = get_agent_commits()
    if not commits:
        print("No agent sessions found in recent history.")
        return

    sessions = []
    current = None
    for c in commits:
        if current and current["agent"] == c["agent"]:
            current["commits"].append(c)
            current["total_tokens"] += c.get("tokens", 0)
        else:
            if current:
                sessions.append(current)
            current = {
                "agent": c["agent"],
                "start": c["short"],
                "end": c["short"],
                "commits": [c],
                "total_tokens": c.get("tokens", 0),
            }
    if current:
        sessions.append(current)

    print(f"{'#':<4} {'Agent':<20} {'Commits':<8} {'Tokens':<10} {'Range'}")
    print(f"{'─'*4} {'─'*20} {'─'*8} {'─'*10} {'─'*30}")
    for i, s in enumerate(sessions):
        n = len(s["commits"])
        rng = f"{s['end'][:10]}..{s['start'][:10]}" if n > 1 else s["start"][:10]
        print(f"{i+1:<4} {s['agent']:<20} {n:<8} {s['total_tokens']:<10} {rng}")

    if sessions:
        print(f"\nTotal: {sum(len(s['commits']) for s in sessions)} agent commits across {len(sessions)} sessions")


def squash(start):
    """Squash all commits from start to HEAD into one clean commit."""
    commits = get_agent_commits(start)
    if not commits:
        print(f"No agent commits found from {start}")
        return

    n = len(commits)
    total_tokens = sum(c.get("tokens", 0) for c in commits)
    tools = set()
    for c in commits:
        for t in c.get("tools", []):
            tools.add(t)

    # Generate squash message from agent notes
    lines = [f"Agent: {commits[-1].get('agent', '?')}"]
    lines.append(f"Model: {commits[-1].get('model', '?')}")
    lines.append(f"Tokens: {total_tokens:,}")
    lines.append(f"Tools: {', '.join(sorted(tools))}")
    lines.append(f"Commits squashed: {n}")
    lines.append("")
    summaries = [c.get("summary", c["subject"]) for c in commits]
    # Deduplicate
    seen = set()
    unique = []
    for s in summaries:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    lines.extend(unique)

    msg = "\n".join(lines)

    print(f"Squashing {n} commits from {start[:12]} into one...")
    print(f"Tools used: {', '.join(sorted(tools))}")
    print(f"Total tokens: {total_tokens:,}")

    try:
        git("reset", "--soft", start)
        git("commit", "-m", msg)
        new_head = git("rev-parse", "--short", "HEAD")
        print(f"Squashed into {new_head}")
    except RuntimeError as e:
        print(f"Error: {e}")
        print("Run: git reset --hard ORIG_HEAD to recover")


def discard(start):
    """Discard all agent commits from start to HEAD (destructive)."""
    commits = get_agent_commits(start)
    if not commits:
        print(f"No agent commits found from {start}")
        return

    n = len(commits)
    parent = None
    try:
        parent = git("rev-parse", start + "^")
    except RuntimeError:
        parent = "HEAD~" + str(n)

    confirm = input(f"Discard {n} agent commits? [y/N] ").strip().lower()
    if confirm != "y":
        print("Aborted.")
        return

    try:
        git("reset", "--hard", parent)
        print(f"Discarded {n} commits. Now at: {git('rev-parse','--short','HEAD')}")
    except RuntimeError as e:
        print(f"Error: {e}")


def edit(commit):
    """Edit an agent commit (ammend the commit message with agent metadata)."""
    try:
        current = git("rev-parse", "--short", "HEAD")
        git("rebase", "-i", commit + "^")
        # If rebase succeeded, re-attach agent notes
        # (git notes survive rebase in most cases)
        print(f"Interactive rebase from {commit[:12]} complete.")
    except RuntimeError as e:
        print(f"Error: {e}")


def summary():
    """Show agent work summary for current branch."""
    commits = get_agent_commits()
    if not commits:
        print("No agent commits found.")
        return

    total_tokens = 0
    tools = set()
    models = set()
    agents = set()

    for c in commits:
        total_tokens += c.get("tokens", 0)
        for t in c.get("tools", []):
            tools.add(t)
        if c.get("model"):
            models.add(c["model"])
        agents.add(c.get("agent", "?"))

    print(f"{'═'*50}")
    print(f"  Agent Work Summary")
    print(f"{'═'*50}")
    print(f"  Commits: {len(commits)}")
    print(f"  Tokens: {total_tokens:,}")
    print(f"  Agents: {', '.join(sorted(agents))}")
    print(f"  Models: {', '.join(sorted(models))}")
    print(f"  Tools: {', '.join(sorted(tools))}")
    print(f"  First: {commits[0]['short']} ({commits[0]['subject'][:40]})")
    print(f"  Last:  {commits[-1]['short']} ({commits[-1]['subject'][:40]})")
    print(f"{'═'*50}")


def split(commit):
    """Split a multi-file commit into per-file commits."""
    try:
        files = git("diff-tree", "--no-commit-id", "--name-only", "-r", commit).splitlines()
    except RuntimeError:
        files = git("show", "--name-only", "--format=", commit).splitlines()
        files = [f for f in files if f.strip()]

    if not files:
        print("No files found in commit.")
        return

    print(f"Splitting {commit[:12]} ({len(files)} files):\n")
    for f in files:
        print(f"  {f}")

    confirm = input(f"\nSplit into {len(files)} commits? [y/N] ").strip().lower()
    if confirm != "y":
        print("Aborted.")
        return

    try:
        parent = git("rev-parse", commit + "^")
        git("reset", "--soft", parent)
        for f in files:
            try:
                git("reset", "HEAD", f)
                git("add", f)
                git("commit", "-m", f"agent: {f}")
            except RuntimeError:
                pass
        print(f"Split into {len(files)} per-file commits.")
    except RuntimeError as e:
        print(f"Error: {e}")


def sign(start):
    """Add captain signature to agent commits."""
    commits = get_agent_commits(start)
    if not commits:
        print(f"No agent commits found from {start}")
        return

    # Rebase with signoff
    n = len(commits)
    try:
        git("rebase", "--exec", "git commit --amend --signoff", start + "^")
        print(f"Signed {n} agent commits with captain signoff.")
    except RuntimeError as e:
        print(f"Error: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="git-agent-rebase: Manage agent work sessions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("session", help="List agent sessions")
    sub.add_parser("summary", help="Agent work summary")

    sq = sub.add_parser("squash", help="Squash agent commits")
    sq.add_argument("start", help="Start commit")

    disc = sub.add_parser("discard", help="Discard agent commits")
    disc.add_argument("start", help="Start commit")

    ed = sub.add_parser("edit", help="Interactive edit")
    ed.add_argument("commit", help="Commit to edit from")

    sp = sub.add_parser("split", help="Split commit by file")
    sp.add_argument("commit", help="Commit to split")

    sg = sub.add_parser("sign", help="Captain signoff")
    sg.add_argument("start", help="Start commit")

    args = parser.parse_args()

    if args.cmd == "session":
        session(args)
    elif args.cmd == "summary":
        summary()
    elif args.cmd == "squash":
        squash(args.start)
    elif args.cmd == "discard":
        discard(args.start)
    elif args.cmd == "edit":
        edit(args.commit)
    elif args.cmd == "split":
        split(args.commit)
    elif args.cmd == "sign":
        sign(args.start)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
