import os
import stat
import subprocess

from tests.helpers import TempRepo, j

HOME_PATH = j("/Us", "ers/alice/x")


class InstallTest(TempRepo):
    def hook(self, name):
        return os.path.join(self.repo, ".git", "hooks", name)

    def read(self, name):
        with open(self.hook(name)) as f:
            return f.read()

    def commit(self, message="add file"):
        return subprocess.run(["git", "commit", "-q", "-m", message], cwd=self.repo, env=self.env,
                              capture_output=True, text=True)

    def test_install_blocks_bad_commits_and_uninstall_removes(self):
        r = self.run_bin("install-git-hooks")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for name in ("pre-commit", "commit-msg"):
            self.assertTrue(os.stat(self.hook(name)).st_mode & stat.S_IXUSR)

        self.stage("a.txt", f"{HOME_PATH}\n")
        bad = self.commit()
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("ERROR home path: a.txt:1", bad.stdout + bad.stderr)

        self.stage("a.txt", "fine\n")
        bad_msg = self.commit(j("add file\n\nCo-Authored", "-By: Claude <bot@example.com>"))
        self.assertNotEqual(bad_msg.returncode, 0)
        self.assertEqual(self.commit().returncode, 0)

        self.assertEqual(self.run_bin("install-git-hooks", "--uninstall").returncode, 0)
        self.assertFalse(os.path.exists(self.hook("pre-commit")))
        self.assertFalse(os.path.exists(self.hook("commit-msg")))

    def test_reinstall_is_fine(self):
        self.run_bin("install-git-hooks")
        self.assertEqual(self.run_bin("install-git-hooks").returncode, 0)

    def test_existing_hook_is_kept(self):
        mine = "#!/bin/sh\necho mine\n"
        os.makedirs(os.path.dirname(self.hook("pre-commit")), exist_ok=True)
        with open(self.hook("pre-commit"), "w") as f:
            f.write(mine)
        r = self.run_bin("install-git-hooks")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Add this line", r.stdout)
        self.assertEqual(self.read("pre-commit"), mine)
        self.assertTrue(os.path.exists(self.hook("commit-msg")))
        self.run_bin("install-git-hooks", "--uninstall")
        self.assertEqual(self.read("pre-commit"), mine)

    def test_lines_added_to_our_hook_are_kept(self):
        self.run_bin("install-git-hooks")
        with open(self.hook("pre-commit"), "a") as f:
            f.write("npm test\n")
        edited = self.read("pre-commit")
        r = self.run_bin("install-git-hooks")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.read("pre-commit"), edited)
        r = self.run_bin("install-git-hooks", "--uninstall")
        self.assertIn("Remove this line", r.stdout)
        self.assertEqual(self.read("pre-commit"), edited)
        self.assertFalse(os.path.exists(self.hook("commit-msg")))

    def test_hooks_from_an_old_clone_path_are_replaced(self):
        self.run_bin("install-git-hooks")
        text = self.read("pre-commit")
        with open(self.hook("pre-commit"), "w") as f:
            f.write(text.replace("commit-hygiene --staged", "old/commit-hygiene --staged"))
        self.run_bin("install-git-hooks")
        self.assertEqual(self.read("pre-commit"), text)

    def test_no_shared_folder_note_in_a_linked_worktree(self):
        self.git("commit", "-q", "--allow-empty", "-m", "init")
        tree = os.path.join(self.tmp, "tree")
        self.git("worktree", "add", "-q", tree)
        r = self.run_bin("install-git-hooks", cwd=tree)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("note:", r.stdout)

    def test_honours_core_hooks_path(self):
        self.git("config", "core.hooksPath", "githooks")
        r = self.run_bin("install-git-hooks")
        self.assertTrue(os.path.exists(os.path.join(self.repo, "githooks", "pre-commit")))
        self.assertNotIn("outside this repo", r.stdout)

    def test_warns_when_hooks_path_is_shared(self):
        shared = os.path.join(self.tmp, "shared-hooks")
        self.git("config", "core.hooksPath", shared)
        r = self.run_bin("install-git-hooks")
        self.assertIn("outside this repo", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(shared, "pre-commit")))

    def test_outside_a_repo(self):
        outside = os.path.join(self.tmp, "plain")
        os.makedirs(outside)
        self.assertNotEqual(self.run_bin("install-git-hooks", cwd=outside).returncode, 0)
