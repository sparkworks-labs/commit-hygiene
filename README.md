# commit-hygiene

Two small tools for keeping a repository clean when you, or a coding agent working for you, commit and push.

- `bin/commit-hygiene` scans staged changes, a commit message or a whole tree for home folder paths, personal email
  addresses, tokens and private keys, debug logs, AI tool attribution and company terms you list in a local file.
- `bin/git-guard` is a hook for Claude Code and Cursor. When the agent runs a shell command that pushes, the tool
  stops and asks you first. Force-pushes and pushes that delete remote refs get a separate warning. You can list
  repositories where a normal push needs no question.

Needs Python 3.8 or later and git, on macOS or Linux. Standard library only, no network access. Windows is untested.

## Install

Clone it somewhere stable. The hooks point at that folder by absolute path, so moving it later breaks them.

```sh
git clone https://github.com/sparkworks-labs/commit-hygiene.git ~/tools/commit-hygiene
```

Then check any repository you have:

```sh
cd /path/to/your/repo
~/tools/commit-hygiene/bin/commit-hygiene --all
```

To type `commit-hygiene` without the path, as the examples under [Usage](#usage) do, add this line to your shell
profile (`~/.zshrc` or `~/.bashrc`) and open a new terminal:

```sh
export PATH="$HOME/tools/commit-hygiene/bin:$PATH"
```

If you cloned to another folder, use that path here and in the hook examples below. To uninstall, run
`install-git-hooks --uninstall` in each repository that has the hooks, remove `git-guard` from your Claude Code or
Cursor settings, and delete the folder.

## Checks

`commit-hygiene` reports ERROR or WARN. Errors fail the run; warnings are printed and do not.

| Rule | Level | Catches |
|---|---|---|
| `home path` | error | Paths under `/Users/<name>/`, `/home/<name>/` and `C:\Users\<name>\`. The placeholder names `you`, `user`, `username`, `example`, and the shared folders `Shared` and `Public`, are allowed. |
| `personal email` | error | Addresses at common free mail providers: Gmail, Yahoo, Outlook, Hotmail, Live, iCloud, me.com, AOL, Proton. Not checked in commit messages, where sign-off trailers carry real addresses on purpose. |
| `token` | error | GitHub (`ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, `github_pat_`), GitLab (`glpat-`), Atlassian, Anthropic, OpenAI, Slack (`xox?-`), AWS access key ids, Google API keys, Stripe live keys, npm tokens and PEM private key blocks. |
| `AI attribution` | error | A co-author trailer that names an AI tool, "Generated with/by/using" followed by a tool name, the robot emoji followed by "Generated", and the Anthropic no-reply address. A co-author trailer for a person passes. |
| `company` | error | Any term from your terms file, as a whole word, case-insensitive, in a line or in a file path. Off unless turned on, see [Company terms](#company-terms). |
| `debug log` | warn | Lines that start with `console.log(`, `console.debug(`, `debugger;` or a `print("DEBUG` call. |
| `AI/tool mention` | warn | The words Claude, ChatGPT, Copilot, Anthropic and OpenAI. Not reported under `.claude/`, `.cursor/`, `agents/`, `skills/`, `AGENTS.md` or `CLAUDE.md`, where tool names belong. |

Error lines print the file and line number only, so a secret never ends up in a terminal log or CI output. Warning
lines include the first 100 characters of the line.

Lock files, minified JavaScript, snapshots, images and anything under `dist/` are skipped.

## Usage

```
commit-hygiene [--staged]        lines added in the staged changes (default)
commit-hygiene --all             every tracked and untracked file that is not ignored, whole content
commit-hygiene --message FILE    a commit message file, for a commit-msg hook
  --terms FILE                   company terms file; turns the company rule on for this run
  --quiet                        print errors only
```

Run it anywhere inside the repository. Paths in the output and in `.commit-hygiene` are relative to the repo root.
Use `--all` before you make a repository public.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | No errors. Warnings may have been printed. |
| 1 | One or more errors. |
| 2 | Bad arguments, not inside a git repository, or the message file could not be read. |

`git-guard` always exits 0. It answers through the JSON it prints, and prints nothing when the command is allowed.

## Hooks

### Git pre-commit and commit-msg hooks

From inside the repository you want to protect:

```sh
~/tools/commit-hygiene/bin/install-git-hooks
```

This writes a `pre-commit` hook that runs `commit-hygiene --staged` and a `commit-msg` hook that runs
`commit-hygiene --message`. It uses the folder git uses for hooks, so `core.hooksPath` is honoured. If a hook of that
name already exists and was not written by this script, it is left alone and the line to add is printed. Remove the
hooks with `install-git-hooks --uninstall`; it only deletes hooks it wrote and that you have not added lines to.

To add the checks to hooks you manage yourself, put these lines in them:

```sh
# .git/hooks/pre-commit
"$HOME/tools/commit-hygiene/bin/commit-hygiene" --staged || exit $?

# .git/hooks/commit-msg
"$HOME/tools/commit-hygiene/bin/commit-hygiene" --message "$1" || exit $?
```

`git commit --no-verify` skips both hooks.

### Claude Code hook

Add `git-guard` as a `PreToolUse` hook on the Bash tool in `~/.claude/settings.json` (all projects) or
`.claude/settings.json` (one project). Merge this into the file; keep the hooks you already have.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command", "command": "$HOME/tools/commit-hygiene/bin/git-guard", "timeout": 10 }
        ]
      }
    ]
  }
}
```

For a project setting where `commit-hygiene` is vendored into the project, use
`"$CLAUDE_PROJECT_DIR"/tools/commit-hygiene/bin/git-guard` so the hook only ever runs the project's own copy.

When the agent runs a push, `git-guard` answers `"permissionDecision": "ask"` with the reason, and Claude Code shows
its approval prompt. In a `claude -p` run nobody can answer the prompt, so expect the push to be refused.

### Cursor hook

Add `git-guard` to `beforeShellExecution` in `~/.cursor/hooks.json` (all projects) or `.cursor/hooks.json` (one
project). Merge this into the file; keep the hooks you already have. Replace `/path/to` with the full path of the folder
that holds your clone.

```json
{
  "version": 1,
  "hooks": {
    "beforeShellExecution": [
      { "command": "/path/to/commit-hygiene/bin/git-guard" }
    ]
  }
}
```

`git-guard` answers `"permission": "ask"` with the reason in `user_message` and `agent_message`.

### What git-guard treats as a push

It splits the command on `;`, `&&`, `||`, pipes, newlines, subshells and backticks, ignores comments and heredoc text,
skips variable assignments and wrappers such as `env`, `sudo`, `timeout` and `xargs`, and looks for `git [global
options] push`. It also looks inside `$(...)`, `sh -c`, `bash -c` and `eval`. A push with `-f`, `--force`,
`--force-with-lease`, `--force-if-includes`, `--mirror`, `--delete`, `-d`, `--prune`, a `+refspec` or a `:refspec`
gets the force-push warning. If the command has unbalanced quotes and contains `git` and `push`, it asks anyway.

### Repositories an agent can push to without asking

By default `git-guard` asks before every push. To let an agent push to some repositories, such as internal ones, list
their remotes in a file on your machine:

```sh
mkdir -p ~/.config/commit-hygiene
cp ~/tools/commit-hygiene/examples/push-allow.example ~/.config/commit-hygiene/push-allow
```

Then open the copy and replace the placeholders. Each line is a pattern for the host and path of the push URL, without
`https://`, `git@` or `.git`. HTTPS and SSH URLs are both matched. `*` matches anything, also `/`, and capital letters
do not matter. Include the port if the URL has one.

```
github.com/acme/internal-*
gitlab.acme.example/tools/*
```

For a listed remote `git-guard` stays silent, and the permission settings of Claude Code or Cursor decide as usual.

- Force-pushes and pushes that delete remote refs always ask.
- `git-guard` looks up where the push goes in the repository's git config, so a push from a listed repository to another
  remote still asks. If a remote has several push URLs, all of them must be listed.
- When it is not sure, it asks. That includes a push to a URL instead of a named remote, a push with `--no-verify`, and
  a push that follows `git remote`, `git config`, `sudo` or a variable assignment in the same command.
- The list is ignored when it lies inside the repository being pushed, so a repository cannot allow itself.

## Configuration

### `.commit-hygiene`

An optional file at the repo root. Each line is `<rule>: <path-glob>` to allow a rule for matching files, or
`enable: company` to turn the company rule on for this repo. Lines starting with `#` are comments.

```
# docs show example output
home path: docs/*
debug log: scripts/*
enable: company
```

Globs use Python `fnmatch`, so `*` also matches `/`.

To allow one line, put `commit-hygiene:allow` anywhere on it, usually in a comment.

### Company terms

The `company` rule catches names you never want in a repository: employer, client and product names, internal
hosts, project keys, colleagues' handles. The list lives in a file on your machine, never in the repository.

1. Copy the example list, then open the copy and replace the placeholders:

   ```sh
   mkdir -p ~/.config/commit-hygiene
   cp ~/tools/commit-hygiene/examples/terms.example ~/.config/commit-hygiene/terms
   ```

2. Turn the rule on per repository with `enable: company` in `.commit-hygiene`, or for one run with
   `--terms FILE`.

The terms file is found in this order: `--terms FILE`, the `COMMIT_HYGIENE_TERMS` environment variable,
`$XDG_CONFIG_HOME/commit-hygiene/terms` (default `~/.config/commit-hygiene/terms`). When the rule is on and the file
is missing or has no terms, that is an error, so a typo in the path does not silently turn the check off.

The rule is opt-in per repository so that work repositories, which are full of the company's name, do not fail.

### Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `COMMIT_HYGIENE_TERMS` | `commit-hygiene` | Path to the company terms file. |
| `XDG_CONFIG_HOME` | both | Base folder for the default terms file and for `push-allow`. Default `~/.config`. |

## Limitations

- The checks are regular expressions over text. They miss secrets without a known prefix, base64 or otherwise
  encoded values, and anything split across lines. They are a last check before a commit, not a secret scanner.
- `--staged` only sees lines added in the staged diff. A problem already committed is only found by `--all`, and
  not at all once it is only in history; rewriting history is outside this tool.
- Binary files are skipped. That includes UTF-16 text, which git also treats as binary.
- `home path` needs a slash after the user name, so a path that ends at the home folder itself is not reported.
- `AI attribution` goes by name, so a co-author called Claude or Devin is reported too. If you work with one, add
  `AI attribution: commit message` to `.commit-hygiene`.
- `.commit-hygiene` is part of the repository, so anyone who can commit to it can allow a rule for every file.
  Review changes to it like any other code.
- The git hooks can be skipped with `--no-verify`, and they only exist in clones where someone installed them.
- `git-guard` reads the command text the agent sends to its shell tool. It does not see pushes made by scripts,
  Makefiles, git aliases, shell aliases or functions, or other programs that push for you (for example a CLI that
  creates a pull request and pushes the branch). It is a prompt to slow down, not a sandbox.
- `git-guard` checks the push-allow list before the command runs. A script earlier in the same command could still
  change the remote. An agent that can write to your home folder could also edit the list. It is a
  convenience for repositories you trust, not a security boundary.
- `git-guard` fails open: if the hook input is not the JSON it expects, it allows the command and prints nothing,
  so a format change in Claude Code or Cursor never blocks your shell.
- The hook payload and response formats belong to Claude Code and Cursor and may change. `git-guard` handles the
  `PreToolUse` and `beforeShellExecution` formats as they are documented at the time of writing.

## Tests

```
python3 -m unittest
```

Run from the repository root. Tests create temporary repositories with their own git config and never touch your
global settings.

## License

MIT. See [LICENSE](LICENSE).
