# SPDX-License-Identifier: MIT

from tests.testcase import ActionTestCase

BOT_EMAIL = "bot@example.com"


class TestCheckStranded(ActionTestCase):
    def setUp(self):
        super().setUp()
        self.given_file("app.txt", "1.0.0\n")
        self.given_file("CHANGELOG.md", "# Changelog\n")
        self.git("add", "app.txt", "CHANGELOG.md")
        self.given_commit("Release 1.0.0", "1.0.0")
        self.git("checkout", "-q", "-b", "develop")
        self.given_file("app.txt", "1.1.0\n")
        self.git("add", "app.txt")
        self.tested_sha = self.given_commit("Add feature")

    def check_stranded(self, version="1.1.0", changelog="false"):
        return self.run_action("check-stranded", TESTED_SHA=self.tested_sha, VERSION=version, AUTHOR_EMAIL=BOT_EMAIL,
                               CHANGELOG=changelog, BASE="main", BRANCH="develop")

    def given_release_on_main(self, source, message="Release 1.1.0", email=BOT_EMAIL, changelog=None):
        self.git("checkout", "-q", "main")
        self.git("read-tree", "-u", "--reset", source)
        if changelog is not None:
            self.given_file("CHANGELOG.md", changelog)
            self.git("add", "CHANGELOG.md")
        self.git("-c", "user.name=Bot", "-c", f"user.email={email}", "commit", "-q", "-m", message)
        release = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "develop")
        return release

    def given_develop_commit(self, content, message):
        self.given_file("app.txt", content)
        self.git("add", "app.txt")
        self.tested_sha = self.given_commit(message)

    def test_does_not_supersede_when_main_is_in_the_tested_history(self):
        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("false", self.outputs()["superseding"])

    def test_supersedes_an_unshipped_release_of_the_tested_code(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha)

        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("true", self.outputs()["superseding"])

    def test_supersedes_an_unshipped_release_of_earlier_tested_history(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha)
        self.given_develop_commit("1.1.0 fixed\n", "Fix feature")

        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("true", self.outputs()["superseding"])

    def test_fails_for_a_tagged_release(self):
        # GIVEN
        release = self.given_release_on_main(self.tested_sha)
        self.git("tag", "1.1.0", release)

        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_fails(result)
        self.assertIn("it is tagged, so it shipped", result.stdout)

    def test_fails_for_a_commit_by_another_author(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha, email="person@example.com")

        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_fails(result)
        self.assertIn("it isn't the bot's Release 1.1.0", result.stdout)

    def test_fails_for_a_release_of_another_version(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha)

        # WHEN
        result = self.check_stranded(version="1.2.0")

        # THEN
        self.assert_fails(result)
        self.assertIn("it isn't the bot's Release 1.2.0", result.stdout)

    def test_fails_when_the_released_code_is_not_in_the_tested_history(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha)
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.given_develop_commit("1.1.0 reworked\n", "Add feature")

        # WHEN
        result = self.check_stranded()

        # THEN
        self.assert_fails(result)
        self.assertIn("its code isn't in develop", result.stdout)
        self.assertIn("keeping develop's code and CHANGELOG", result.stdout)

    def test_changelog_may_differ_only_in_changelog_mode(self):
        # GIVEN
        self.given_release_on_main(self.tested_sha, changelog="# Changelog\n\n## [1.1.0] - today\n")

        # WHEN
        without_changelog = self.check_stranded(changelog="false")
        with_changelog = self.check_stranded(changelog="true")

        # THEN
        self.assert_fails(without_changelog)
        self.assert_succeeds(with_changelog)
        self.assertEqual("true", self.outputs()["superseding"])
