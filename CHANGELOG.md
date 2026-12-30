# Changelog

## 0.1.0 - 2026-12-30

First public release.

**`commit-hygiene`** checks staged changes, a commit message or the whole tree for home folder paths, personal email
addresses, tokens and private keys, debug logs, AI tool attribution, and company names from a list you keep on your own
machine. Findings that may hold a secret print the file and line number, never the text.

**`git-guard`** is a hook for Claude Code and Cursor. When the agent runs a `git push`, you are asked first.
Force-pushes and pushes that delete remote refs get a separate warning. You can list repositories, such as internal
ones, where a normal push needs no question.

**`install-git-hooks`** adds the checks to a repository as `pre-commit` and `commit-msg` hooks, and removes them again.
Hooks you wrote, or added lines to, are left alone.

Needs Python 3.8 or later and git, on macOS or Linux. Nothing else to install, and no network access.

Know before you rely on it:

- It is a last check before a commit, not a full secret scanner. It finds tokens by their known prefixes.
- It does not look through git history.
- `git-guard` reads the command the agent runs. It does not see a push made inside a script, a Makefile or an alias.
- The Cursor hook is tested against the documented format, not inside Cursor itself.
- Windows is untested.
