import os

from tests.helpers import TempRepo, j

HOME_PATH = j("/Us", "ers/alice/project/notes.txt")
EMAIL = j("alice", "@", "gmail.com")
GITHUB_TOKEN = j("gh", "p_", "a" * 36)


class StagedTest(TempRepo):
    def scan(self, *args, **kw):
        return self.run_bin("commit-hygiene", *args, **kw)

    def assertError(self, result, label, where):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"ERROR {label}: {where}", result.stdout)

    def test_clean_change_passes(self):
        self.stage("a.txt", "hello\n")
        r = self.scan("--staged")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("0 error(s), 0 warning(s)", r.stdout)

    def test_staged_is_default(self):
        self.stage("a.txt", f"see {HOME_PATH}\n")
        self.assertError(self.scan(), "home path", "a.txt:1")

    def test_home_paths(self):
        lines = [
            f"open {HOME_PATH}",
            j("cd /ho", "me/bob/src"),
            j("C:", "\\", "Users", "\\", "carol", "\\", "app"),
        ]
        self.stage("a.txt", "\n".join(lines) + "\n")
        r = self.scan()
        for n in (1, 2, 3):
            self.assertIn(f"ERROR home path: a.txt:{n}", r.stdout)

    def test_placeholder_home_paths_pass(self):
        self.stage("a.txt", j("/Us", "ers/you/project\n/Us", "ers/Shared/x\n/ho", "me/user/src\n~/project\n",
                              "/Us", "ers/<name>/x\nC:", "\\", "Users", "\\", "<name>", "\\", "x\n"))
        self.assertEqual(self.scan().returncode, 0)

    def test_error_lines_do_not_echo_the_secret(self):
        self.stage("config.py", f"TOKEN = '{GITHUB_TOKEN}'\n")
        r = self.scan()
        self.assertError(r, "token", "config.py:1")
        self.assertNotIn(GITHUB_TOKEN, r.stdout)

    def test_warning_text_not_printed_on_a_line_with_an_error(self):
        self.stage("app.js", f"  console.log('{GITHUB_TOKEN}')\n")
        r = self.scan()
        self.assertError(r, "token", "app.js:1")
        self.assertNotIn(GITHUB_TOKEN, r.stdout)

    def test_tokens(self):
        tokens = [
            GITHUB_TOKEN,
            j("glp", "at-", "b" * 20),
            j("sk-", "ant-", "c" * 24),
            j("xo", "xb-", "1" * 12),
            j("AK", "IA", "ABCDEFGHIJKLMNOP"),
            j("AI", "za", "d" * 35),
            j("sk-", "proj-", "e" * 40),
            j("np", "m_", "f" * 36),
            j("-----BEGIN ", "RSA PRIVATE KEY-----"),
            j("x = '\\n", "gh", "p_", "a" * 36, "'"),
        ]
        self.stage("a.txt", "\n".join(tokens) + "\n")
        r = self.scan()
        for n in range(1, len(tokens) + 1):
            self.assertIn(f"ERROR token: a.txt:{n}", r.stdout)

    def test_personal_email(self):
        self.stage("a.txt", f"contact {EMAIL}\nteam@example.com\n")
        r = self.scan()
        self.assertError(r, "personal email", "a.txt:1")
        self.assertNotIn("a.txt:2", r.stdout)

    def test_ai_attribution(self):
        lines = [
            j("Co-Authored", "-By: Claude <bot@example.com>"),
            j("Generated", " with [Claude Code](https://example.com)"),
            j("\U0001F916", " Generated with a tool"),
        ]
        self.stage("CHANGELOG.md", "\n".join(lines) + "\n")
        r = self.scan()
        for n in (1, 2, 3):
            self.assertIn(f"ERROR AI attribution: CHANGELOG.md:{n}", r.stdout)

    def test_human_co_author_and_prose_pass(self):
        self.stage("a.txt", j("Co-Authored", "-By: Jane Doe <jane@example.com>\n",
                              "A co-authored", "-by: line that names Claude is blocked.\n"))
        self.assertEqual(self.scan().returncode, 0)

    def test_warnings_do_not_fail(self):
        self.stage("app.js", "  console.log('x')\nuse " + j("Cla", "ude") + " here\n")
        r = self.scan()
        self.assertEqual(r.returncode, 0)
        self.assertIn("WARN  debug log: app.js:1", r.stdout)
        self.assertIn("WARN  AI/tool mention: app.js:2", r.stdout)

    def test_control_characters_not_printed_in_warnings(self):
        self.stage("app.js", "console.log('x')\x1b[2K\ry\n")
        r = self.scan()
        self.assertIn("console.log('x')?[2K?y", r.stdout)

    def test_ai_named_co_author_can_be_allowed_by_config(self):
        self.write(".commit-hygiene", "AI attribution: commit message\n")
        p = self.write("msg", j("fix: thing\n\nCo-Authored", "-By: Devin Doe <devin@example.com>\n"))
        self.assertEqual(self.scan("--message", p).returncode, 0)

    def test_quiet_prints_errors_only(self):
        self.stage("app.js", "  console.log('x')\n")
        r = self.scan("--quiet")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_tool_names_allowed_in_agent_config(self):
        self.stage(".claude/settings.md", "use " + j("Cla", "ude") + "\n")
        self.assertNotIn("WARN", self.scan().stdout)

    def test_inline_allow(self):
        self.stage("a.txt", f"{HOME_PATH}  # commit-hygiene:allow\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_config_allow_glob(self):
        self.write(".commit-hygiene", "# docs show example paths\nhome path: docs/*\n")
        self.stage("docs/setup.md", f"{HOME_PATH}\n")
        self.stage("src/app.txt", f"{HOME_PATH}\n")
        r = self.scan()
        self.assertNotIn("docs/setup.md", r.stdout)
        self.assertError(r, "home path", "src/app.txt:1")

    def test_only_added_lines_with_right_line_numbers(self):
        self.stage("a.txt", f"one\n{HOME_PATH}\nthree\n")
        self.git("commit", "-q", "--no-verify", "-m", "init")
        self.stage("a.txt", f"one\n{HOME_PATH}\nthree\nfour\n{EMAIL}\n")
        r = self.scan()
        self.assertNotIn("home path", r.stdout)
        self.assertError(r, "personal email", "a.txt:5")

    def test_added_line_that_looks_like_a_diff_header(self):
        self.stage("a.txt", f"++ {HOME_PATH}\n")
        self.assertError(self.scan(), "home path", "a.txt:1")

    def test_color_config_does_not_break_parsing(self):
        self.git("config", "color.ui", "always")
        self.git("config", "diff.noprefix", "true")
        self.stage("a.txt", f"{HOME_PATH}\n")
        self.assertError(self.scan(), "home path", "a.txt:1")

    def test_text_that_is_not_utf8_is_scanned(self):
        with open(os.path.join(self.repo, "latin1.txt"), "wb") as f:
            f.write(b"caf\xe9 " + HOME_PATH.encode() + b"\n")
        self.git("add", "latin1.txt")
        for mode in ("--staged", "--all"):
            self.assertError(self.scan(mode), "home path", "latin1.txt:1")

    def test_binary_files_skipped(self):
        with open(os.path.join(self.repo, "blob.bin"), "wb") as f:
            f.write(b"\0" + HOME_PATH.encode() + b"\n")
        self.git("add", "blob.bin")
        for mode in ("--staged", "--all"):
            self.assertEqual(self.scan(mode).returncode, 0)

    def test_control_characters_do_not_hide_text_or_shift_line_numbers(self):
        self.stage("a.txt", f"a\f{HOME_PATH}\nb\r{HOME_PATH}\nc\u2028{HOME_PATH}\n")
        for mode in ("--staged", "--all"):
            r = self.scan(mode)
            for n in (1, 2, 3):
                self.assertError(r, "home path", f"a.txt:{n}")

    def test_file_name_with_spaces(self):
        self.write(".commit-hygiene", "home path: my notes.txt\n")
        self.stage("my notes.txt", f"{HOME_PATH}\n")
        r = self.scan()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_symlink_target(self):
        os.symlink(HOME_PATH, os.path.join(self.repo, "link"))
        self.git("add", "link")
        for mode in ("--staged", "--all"):
            self.assertError(self.scan(mode), "home path", "link:1")

    def test_lock_files_skipped(self):
        self.stage("yarn.lock", f"{HOME_PATH}\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_not_a_repo(self):
        outside = os.path.join(self.tmp, "plain")
        os.makedirs(outside)
        r = self.scan(cwd=outside)
        self.assertEqual(r.returncode, 2)

    def test_unknown_argument(self):
        self.assertEqual(self.scan("--nope").returncode, 2)

    def test_help(self):
        r = self.scan("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--staged", r.stdout)


class CompanyTermsTest(TempRepo):
    def terms(self, text):
        p = os.path.join(self.tmp, "terms")
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_off_unless_enabled(self):
        self.stage("a.txt", "acme portal\n")
        r = self.run_bin("commit-hygiene", env={"COMMIT_HYGIENE_TERMS": self.terms("acme\n")})
        self.assertEqual(r.returncode, 0)

    def test_enabled_without_terms_file_is_an_error(self):
        self.write(".commit-hygiene", "enable: company\n")
        self.stage("a.txt", "hi\n")
        r = self.run_bin("commit-hygiene")
        self.assertEqual(r.returncode, 1)
        self.assertIn("terms file not found", r.stdout)

    def test_empty_terms_file_is_an_error(self):
        self.write(".commit-hygiene", "enable: company\n")
        self.stage("a.txt", "hi\n")
        r = self.run_bin("commit-hygiene", env={"COMMIT_HYGIENE_TERMS": self.terms("# nothing yet\n")})
        self.assertIn("no terms", r.stdout)

    def test_terms_from_env(self):
        self.write(".commit-hygiene", "enable: company\n")
        self.stage("a.txt", "the Acme portal\nacmeville\nhost acme-internal.example.com\n")
        r = self.run_bin("commit-hygiene", env={"COMMIT_HYGIENE_TERMS": self.terms("# placeholder\nacme\n")})
        self.assertIn("ERROR company: a.txt:1", r.stdout)
        self.assertNotIn("a.txt:2", r.stdout)
        self.assertIn("ERROR company: a.txt:3", r.stdout)
        self.assertNotIn("Acme portal", r.stdout)

    def test_terms_from_default_location(self):
        os.makedirs(os.path.join(self.home, ".config", "commit-hygiene"))
        with open(os.path.join(self.home, ".config", "commit-hygiene", "terms"), "w") as f:
            f.write("acme\n")
        self.write(".commit-hygiene", "enable: company\n")
        self.stage("a.txt", "acme\n")
        self.assertIn("ERROR company: a.txt:1", self.run_bin("commit-hygiene").stdout)

    def test_terms_flag_turns_rule_on(self):
        self.stage("acme/readme.txt", "hello\n")
        r = self.run_bin("commit-hygiene", "--terms", self.terms("acme\n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("ERROR company: acme/readme.txt (file path)", r.stdout)


    def test_renamed_file_path(self):
        self.stage("a.txt", "hello\n")
        self.git("commit", "-q", "--no-verify", "-m", "init")
        self.git("mv", "a.txt", "acme.txt")
        r = self.run_bin("commit-hygiene", "--terms", self.terms("acme\n"))
        self.assertIn("ERROR company: acme.txt (file path)", r.stdout)


class AllModeTest(TempRepo):
    def test_scans_committed_and_untracked_but_not_ignored(self):
        self.stage("committed.txt", f"{HOME_PATH}\n")
        self.git("commit", "-q", "--no-verify", "-m", "init")
        self.write("untracked.txt", f"{EMAIL}\n")
        self.write(".gitignore", "ignored.txt\n")
        self.write("ignored.txt", f"{HOME_PATH}\n")
        r = self.run_bin("commit-hygiene", "--all")
        self.assertIn("ERROR home path: committed.txt:1", r.stdout)
        self.assertIn("ERROR personal email: untracked.txt:1", r.stdout)
        self.assertNotIn("ignored.txt", r.stdout)

    def test_paths_are_repo_relative_from_a_subfolder(self):
        self.write(".commit-hygiene", "home path: docs/*\n")
        self.stage("docs/a.md", f"{HOME_PATH}\n")
        self.stage("src/b.txt", f"{HOME_PATH}\n")
        r = self.run_bin("commit-hygiene", "--all", cwd=os.path.join(self.repo, "src"))
        self.assertIn("ERROR home path: src/b.txt:1", r.stdout)
        self.assertNotIn("docs/a.md", r.stdout)


class MessageModeTest(TempRepo):
    def message(self, text):
        p = os.path.join(self.tmp, "COMMIT_EDITMSG")
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_attribution_in_message(self):
        p = self.message(j("fix: thing\n\nCo-Authored", "-By: Claude <bot@example.com>\n"))
        r = self.run_bin("commit-hygiene", "--message", p)
        self.assertEqual(r.returncode, 1)
        self.assertIn("ERROR AI attribution: commit message:3", r.stdout)

    def test_comments_and_sign_off_pass(self):
        p = self.message(f"fix: thing\n\nSigned-off-by: Alice <{EMAIL}>\n"
                         f"# {HOME_PATH}\n# ------------------------ >8 ------------------------\n{HOME_PATH}\n")
        r = self.run_bin("commit-hygiene", "--message", p)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_missing_message_file(self):
        self.assertEqual(self.run_bin("commit-hygiene", "--message", "/nonexistent/msg").returncode, 2)
