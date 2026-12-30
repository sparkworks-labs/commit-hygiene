import json
import os
import subprocess
import sys
import unittest

from tests.helpers import BIN, TempRepo, j

GUARD = os.path.join(BIN, "git-guard")


def run(payload):
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([sys.executable, GUARD], input=stdin, capture_output=True, text=True)


def claude(command, tool="Bash"):
    r = run({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command}})
    return r.returncode, (json.loads(r.stdout)["hookSpecificOutput"] if r.stdout else None)


def cursor(command):
    r = run({"hook_event_name": "beforeShellExecution", "command": command, "cwd": "/tmp"})
    return r.returncode, (json.loads(r.stdout) if r.stdout else None)


class GitGuardTest(unittest.TestCase):
    def assertAsks(self, command, force=False):
        code, out = claude(command)
        self.assertEqual(code, 0)
        self.assertIsNotNone(out, command)
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "ask")
        self.assertEqual("force-push" in out["permissionDecisionReason"], force, command)

    def assertPasses(self, command):
        self.assertEqual(claude(command), (0, None), command)

    def test_plain_push_asks(self):
        for cmd in ("git push", "git push origin main", "git push -u origin HEAD", "/usr/bin/git push",
                    "git -C ../other push", "git -c push.default=current push", "git --no-pager push",
                    "GIT_TRACE=1 git push", "env GIT_TRACE=1 git push", "sudo git push"):
            self.assertAsks(cmd)

    def test_force_push_gets_its_own_warning(self):
        for cmd in ("git push -f", "git push --force", "git push --force-with-lease", "git push -uf origin x",
                    "git push origin +main", "git push origin :old-branch", "git push --delete origin x",
                    "git push -d origin x", "git push --mirror", "git push --force-with-lease=main:abc"):
            self.assertAsks(cmd, force=True)

    def test_push_hidden_in_compound_commands(self):
        for cmd in ("npm test && git push", "git add . ; git commit -m x\ngit push", "make || git push",
                    "(cd sub && git push)", "echo $(git push)", "echo `git push`", "{ git push; }",
                    "bash -c 'git push'", "sh -lc \"git fetch && git push --force\"", "eval git push"):
            self.assertAsks(cmd, force="--force" in cmd)

    def test_push_after_a_line_break_or_joined_separators(self):
        for cmd in ("ls;\ngit push", "ls &&\ngit push", "ls\n\ngit push", "(cd a; ls);git push", "ls &&\n\n  git push",
                    "cd x && \\\ngit push", "git \\\n  push"):
            self.assertAsks(cmd)
        self.assertAsks("git push \\\n  --force", force=True)

    def test_push_behind_a_wrapper_with_options(self):
        for cmd in ("sudo -u deploy git push", "nice -n 10 git push", "timeout 60 git push", "env -u CI git push",
                    "echo origin | xargs git push", "timeout 60 bash -c 'git push'"):
            self.assertAsks(cmd)

    def test_push_in_a_substitution(self):
        for cmd in ('OUT="$(git push 2>&1)"', 'echo "`git push`"', "git -C $(pwd) push",
                    'git -C "$(git rev-parse --show-toplevel)" push', 'echo "$(echo $(git push))"'):
            self.assertAsks(cmd)
        self.assertAsks('OUT="$(git push -f 2>&1)"', force=True)

    def test_quote_in_a_comment_does_not_hide_a_push(self):
        self.assertAsks("# don't wait\ngit push\n# won't fail")
        self.assertAsks("ls # it's fine\ngit push # isn't it")

    def test_heredoc_text_is_not_a_command(self):
        for cmd in ("cat > notes.md <<'EOF'\ngit push\nIt's done.\nEOF", "cat > deploy.sh <<EOF\ngit push --force\nEOF",
                    "python3 - <<'PY'\nx = 'git push'\nPY\ngit status",
                    "git commit -m \"$(cat <<'EOF'\nfix: x\n\ngit push now asks, don't worry\nEOF\n)\""):
            self.assertPasses(cmd)

    def test_push_run_by_or_after_a_heredoc_asks(self):
        for cmd in ("bash <<'EOF'\ngit push\nEOF", "ssh host <<EOF\ngit push\nEOF", "cat <<EOF\n$(git push)\nEOF",
                    "cat > a <<'EOF'\nit's\nEOF\ngit push", "cat > a <<EOF && git push\ntext\nEOF",
                    "cat <<<EOF\ngit push\nEOF"):
            self.assertAsks(cmd)

    def test_comments_and_messages_that_mention_a_push_pass(self):
        for cmd in ("# git push", "ls # then git push", "git commit -m 'fix #12: git push docs'",
                    "git commit -m \"$(cat <<'EOF'\ndocs: say when we push\n\nIt's for git users.\nEOF\n)\"",
                    "sudo -u deploy git status", "timeout 60 make test"):
            self.assertPasses(cmd)

    def test_other_commands_pass(self):
        for cmd in ("git status", "git commit -m 'push the docs'", "echo git push", "git log --grep=push",
                    "git stash push", "grep -r 'git push' .", "ls", "git pull --rebase"):
            self.assertPasses(cmd)

    def test_cursor_format(self):
        code, out = cursor("git push --force")
        self.assertEqual(code, 0)
        self.assertEqual(out["permission"], "ask")
        self.assertIn("force-push", out["user_message"])
        self.assertEqual(out["user_message"], out["agent_message"])
        self.assertEqual(cursor("git status"), (0, None))

    def test_claude_without_event_name(self):
        r = run({"tool_name": "Bash", "tool_input": {"command": "git push"}})
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_other_tools_ignored(self):
        self.assertEqual(claude("git push", tool="Write"), (0, None))

    def test_unbalanced_quotes_lean_towards_asking(self):
        self.assertAsks("git push origin 'main")

    def test_bad_input_passes_silently(self):
        for payload in ("not json", "[]", "{}", json.dumps({"hook_event_name": "PreToolUse", "tool_input": "x"})):
            r = run(payload)
            self.assertEqual((r.returncode, r.stdout), (0, ""), payload)


class PushAllowTest(TempRepo):
    """Pushes to remotes in the user's push-allow file. Nothing here pushes: the hook only reads the command."""

    def setUp(self):
        super().setUp()
        self.remote("origin", "git@github.com:acme/internal-app.git")
        self.remote("public", "https://github.com/acme/website.git")
        self.allow("# internal only\ngithub.com/acme/internal-*\n")

    def remote(self, name, url):
        self.git("remote", "add", name, url)

    def allow(self, text, base=None):
        folder = os.path.join(base or os.path.join(self.home, ".config"), "commit-hygiene")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "push-allow"), "w") as f:
            f.write(text)

    def answer(self, command, cwd=None, env=None, event="PreToolUse"):
        payload = {"hook_event_name": event, "cwd": self.repo if cwd is None else cwd}
        if event == "PreToolUse":
            payload.update(tool_name="Bash", tool_input={"command": command})
        else:
            payload["command"] = command
        r = self.run_bin("git-guard", stdin=json.dumps(payload), env=env, cwd=self.tmp)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return "force" if "force-push" in r.stdout else "ask" if r.stdout else "pass"

    def assertAnswers(self, expected, commands, **kw):
        for cmd in commands:
            with self.subTest(cmd):
                self.assertEqual(self.answer(cmd, **kw), expected)

    def test_listed_remote_passes(self):
        self.assertAnswers("pass", (
            "git push", "git push origin main", "git push -u origin HEAD:feature", "git push --tags",
            "git push 2>&1 | tail -5", "git push >/dev/null 2>&1", "npm test && git push",
            "git add . && git commit -m 'fix: x'\ngit push",
            "git add -A && git commit -m \"$(cat <<'EOF'\nfix(app): don't crash\nEOF\n)\" && git push",
            "git checkout -b feature && git push -u origin feature", "git push && cd ..", "(git push)",
            f"cd {self.repo} && git push", f"git -C {self.repo} push"))
        self.assertAnswers("pass", ("git push",), event="beforeShellExecution")

    def test_other_remote_asks(self):
        self.assertAnswers("ask", ("git push public main", "git push nowhere", "git push && git push public",
                                   "git push git@github.com:acme/internal-app.git",
                                   "git push https://github.com/other/repo.git"))

    def test_force_and_delete_always_ask(self):
        self.assertAnswers("force", ("git push -f", "git push origin +main", "git push origin :old",
                                     "git push --mirror", "git push && git push --force-with-lease"))

    def test_asks_when_the_destination_is_not_certain(self):
        self.assertAnswers("ask", (
            "git remote set-url origin https://example.com/x.git && git push",
            "git config remote.pushDefault public; git push",
            "git remote add status https://example.com/x.git && git push status",
            "git checkout other && git push", "git -c remote.origin.url=https://example.com/x push",
            "git --git-dir=/tmp/x push", "GIT_DIR=/tmp/x git push",
            "export GIT_DIR=/tmp/x; git push", "source env.sh && git push",
            "sudo -u deploy git push", "env GIT_DIR=/tmp/x git push", "bash -c 'git push'", "eval git push",
            "echo public | xargs git push",
            'OUT="$(git push)"', 'git push "$REMOTE"', "git push --repo public",
            "git push --recurse-submodules=on-demand",
            "git push --no-verify", "echo x; cd .. && git push", "git push > log.txt", "git push 'origin"))

    def test_cd_is_followed_only_when_it_must_apply(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        subprocess.run(["git", "init", "-q", other], env=self.env, check=True)
        subprocess.run(["git", "-C", other, "remote", "add", "origin", "https://example.com/x.git"],
                       env=self.env, check=True)
        self.assertAnswers("ask", (f"cd {other} && git push", f"git -C {other} push", "cd ../other && git push"))
        self.assertAnswers("pass", (f"cd {self.repo} && git push", f"cd {self.repo}\ngit push",
                                    "cd ../repo && git push"), cwd=other)
        self.assertAnswers("ask", (f"(cd {self.repo}); git push", f"cd {self.repo} & git push",
                                   f"false && cd {self.repo}; git push",
                                   f"cd {self.repo}/missing; git push", "cd $X && git push",
                                   "cd - && git push"), cwd=other)

    def test_default_remote_follows_git_config(self):
        self.git("config", "remote.pushDefault", "public")
        self.assertAnswers("ask", ("git push",))
        self.git("config", "branch.main.pushRemote", "origin")
        self.assertAnswers("pass", ("git push",))

    def test_every_push_url_must_be_listed(self):
        self.git("remote", "set-url", "--add", "--push", "origin", "git@github.com:acme/internal-app.git")
        self.assertAnswers("pass", ("git push",))
        self.git("remote", "set-url", "--add", "--push", "origin", "https://example.com/mirror.git")
        self.assertAnswers("ask", ("git push",))

    def test_url_rewrites_are_applied(self):
        self.git("config", "url.https://example.com/.pushInsteadOf", "git@github.com:")
        self.assertAnswers("ask", ("git push",))

    def test_config_that_changes_a_plain_push_asks(self):
        for key, value in (("remote.origin.push", "+refs/heads/*"), ("remote.origin.mirror", "true"),
                           ("push.recurseSubmodules", "on-demand")):
            self.git("config", key, value)
            self.assertAnswers("ask", ("git push",))
            self.git("config", "--unset", key)
        self.assertAnswers("pass", ("git push",))

    def test_url_forms(self):
        base = "github.com/acme/internal-app"
        for url, expected in (
                (f"https://{base}", "pass"), (f"https://{base}.git/", "pass"), (f"ssh://git@{base}.git", "pass"),
                (j("https://user:secret", "@", base), "pass"), ("github.com:Acme/Internal-App.git", "pass"),
                ("https://github.com:8443/acme/internal-app", "ask"), (f"https://example.com/{base}", "ask"),
                (j("https://github.com", "@", "example.com/acme/internal-app"), "ask"),
                ("https://github.com/acme/internal-x/../../other/repo", "ask"),
                ("https://github.com/acme/internal-x/%2e%2e/repo", "ask"), (f"ftp://{base}", "ask"),
                (f"/srv/{base}", "ask")):
            with self.subTest(url):
                self.git("remote", "set-url", "origin", url)
                self.assertEqual(self.answer("git push"), expected)

    def test_no_list_or_empty_list_asks(self):
        self.allow("# nothing yet\n\n")
        self.assertAnswers("ask", ("git push",))
        os.remove(os.path.join(self.home, ".config", "commit-hygiene", "push-allow"))
        self.assertAnswers("ask", ("git push",))

    def test_unknown_folder_asks(self):
        for cwd in ("", "relative", "/nonexistent", 7, self.tmp):
            self.assertAnswers("ask", ("git push",), cwd=cwd)

    def test_xdg_config_home(self):
        base = os.path.join(self.tmp, "xdg")
        self.allow("github.com/acme/*\n", base=base)
        self.assertAnswers("pass", ("git push public",), env={"XDG_CONFIG_HOME": base})

    def test_a_repo_cannot_allow_itself(self):
        self.allow("*\n", base=self.repo)
        self.assertAnswers("ask", ("git push",), env={"XDG_CONFIG_HOME": self.repo})
