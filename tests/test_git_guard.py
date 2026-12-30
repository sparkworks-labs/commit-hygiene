import json
import os
import subprocess
import sys
import unittest

from tests.helpers import BIN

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
