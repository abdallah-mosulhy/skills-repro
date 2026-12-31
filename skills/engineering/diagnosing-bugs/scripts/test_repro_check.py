import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import repro_check as rc

CASE = {
    "classname": "test_cart",
    "name": "test_quantity",
    "signal": "quantity duplicated",
}
FAIL = '<failure message="quantity duplicated"/>'


def fixture(body="", attrs="", others=""):
    return (
        f'<testsuites><testsuite><testcase classname="test_cart" name="test_quantity" {attrs}>'
        + body
        + "</testcase>"
        + others
        + "</testsuite></testsuites>"
    ).encode()


RED = fixture(FAIL)
GREEN = fixture()


def check(before=None, after=None, **overrides):
    return rc.compare(
        [RED] if before is None else before,
        [GREEN] if after is None else after,
        **{**CASE, **overrides},
    )


class Reports(unittest.TestCase):
    def test_supported(self):
        self.assertEqual(check()["verdict"], "observed-transition")

    def test_namespace(self):
        data = RED.replace(b"<testsuites>", b'<testsuites xmlns="urn:x">')
        self.assertEqual(check(before=[data])["gaps"], [])

    def test_unrelated_red(self):
        other = fixture('<failure message="different">quantity duplicated</failure>')
        self.assertIn("need-target-before", check(before=[other])["gaps"])

    def test_not_output(self):
        other = fixture("<system-out>quantity duplicated</system-out>")
        self.assertIn("need-target-before", check(before=[other])["gaps"])

    def test_error(self):
        self.assertIn(
            "unclear-after",
            check(after=[fixture('<error message="quantity duplicated"/>')])["gaps"],
        )

    def test_skip(self):
        for f in [
            fixture("<skipped/>"),
            fixture(attrs='status="notrun"'),
            fixture(attrs='disabled="true"'),
        ]:
            self.assertEqual(check(after=[f])["after"]["counts"], {"skipped": 1})

    def test_retry(self):
        for child in ("flakyFailure", "flakyError", "rerunFailure", "rerunError"):
            self.assertEqual(
                check(after=[fixture("<" + child + "/>")])["after"]["counts"],
                {"retried": 1},
            )

    def test_missing(self):
        self.assertEqual(
            check(after=[b"<testsuite/>"])["after"]["counts"], {"missing": 1}
        )

    def test_duplicate(self):
        duplicate = fixture(
            others='<testcase classname="test_cart" name="test_quantity"/>'
        )
        self.assertEqual(check(after=[duplicate])["after"]["counts"], {"duplicate": 1})

    def test_conflicting(self):
        self.assertEqual(
            check(after=[fixture(FAIL + "<skipped/>")])["after"]["counts"],
            {"ambiguous": 1},
        )

    def test_unknown(self):
        for data in (fixture("<custom/>"), fixture(attrs='status="cancelled"')):
            self.assertEqual(check(after=[data])["after"]["counts"], {"unknown": 1})

    def test_renamed(self):
        self.assertEqual(
            check(after=[GREEN.replace(b"test_cart", b"test_orders")])["after"][
                "counts"
            ],
            {"missing": 1},
        )

    def test_reproduces(self):
        self.assertEqual(check(after=[GREEN, RED])["verdict"], "still-reproduces")

    def test_reproduction_counts(self):
        self.assertEqual(
            check(
                before=[GREEN, RED, RED], after=[GREEN, GREEN], min_red=2, min_green=2
            )["gaps"],
            [],
        )
        self.assertIn("need-target-before", check(min_red=2)["gaps"])
        self.assertIn("need-clean-after", check(min_green=2)["gaps"])

    def test_other_regression(self):
        data = fixture(others='<testcase name="unrelated"><error/></testcase>')
        self.assertIn("other-tests-failing-after", check(after=[data])["gaps"])

    def test_no_private_content(self):
        data = fixture('<failure message="PRIVATE quantity duplicated">text</failure>')
        report = json.dumps(check(before=[data]))
        for value in ("PRIVATE", "test_cart", "quantity duplicated", "test_quantity"):
            self.assertNotIn(value, report)

    def test_invalid_input(self):
        for doc in (
            b"<testsuite",
            b"<invalid/>",
            b"<!DOCTYPE a><testsuite/>",
            b"\0",
            b"\xff",
            b"x" * (rc.MAX_BYTES + 1),
        ):
            with self.assertRaises(ValueError):
                check(before=[doc])

    def test_invalid_options(self):
        for opts in (
            {"signal": " "},
            {"name": ""},
            {"before": []},
            {"after": []},
            {"min_green": 0},
            {"min_red": True},
            {"before": [GREEN] * 200},
        ):
            with self.assertRaises(ValueError):
                check(**opts)

    def test_cli(self):
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "before.xml", Path(folder) / "after.xml"
            a.write_bytes(RED)
            b.write_bytes(GREEN)

            def call(after):
                return subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        rc.__file__,
                        "check",
                        "--before",
                        str(a),
                        "--after",
                        str(after),
                        "--classname",
                        CASE["classname"],
                        "--name",
                        CASE["name"],
                        "--signal",
                        CASE["signal"],
                    ],
                    check=False,
                    capture_output=True,
                    timeout=10,
                )

            self.assertEqual(call(b).returncode, 0)
            self.assertEqual(call(a).returncode, 2)
            b.write_bytes(RED)
            self.assertEqual(call(b).returncode, 1)
            b.write_bytes(b"bad")
            self.assertEqual(call(b).returncode, 2)


if __name__ == "__main__":
    unittest.main()
