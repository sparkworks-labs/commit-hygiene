import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")


def j(*parts):
    """Join parts into one string. Test data is assembled at runtime so this repo does not trip its own scanner
    (or a host's secret scanning) with the very strings it tests."""
    return "".join(parts)


class TempRepo(unittest.TestCase):
    """Each test gets an empty git repo, a temp HOME and no global or system git config."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="commit-hygiene-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.home)
        os.makedirs(self.repo)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GIT_") and k not in ("COMMIT_HYGIENE_TERMS", "XDG_CONFIG_HOME")}
        empty = os.path.join(self.tmp, "gitconfig")
        open(empty, "w").close()
        self.env.update({
            "HOME": self.home,
            "GIT_CONFIG_GLOBAL": empty,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
        })
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True)

    def write(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def stage(self, rel, text):
        self.write(rel, text)
        self.git("add", rel)

    def run_bin(self, name, *args, stdin=None, env=None, cwd=None):
        e = dict(self.env)
        e.update(env or {})
        return subprocess.run([sys.executable, os.path.join(BIN, name), *args], input=stdin, cwd=cwd or self.repo,
                              env=e, capture_output=True, text=True)
