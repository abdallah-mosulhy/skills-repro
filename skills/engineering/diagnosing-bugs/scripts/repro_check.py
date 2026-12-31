"""Compare the same exact failure across captured JUnit test runs. Python 3.10+."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_BYTES = 8 * 1024 * 1024
MAX_REPORTS = 200
RETRIES = {"flakyfailure", "flakyerror", "rerunfailure", "rerunerror", "rerun", "retry"}
NONRUN = {
    "skipped",
    "disabled",
    "ignored",
    "notrun",
    "not_run",
    "pending",
    "suppressed",
}
COMPLETED = {"passed", "pass", "success", "completed", "run", "ok"}
OUTCOMES = {"failure", "error", "skipped"}


def tag(elem):
    return elem.tag.rsplit("}", 1)[-1].lower()


def read_xml(data: bytes):
    if len(data) > MAX_BYTES:
        raise ValueError("Report exceeds 8 MiB")
    text = data.decode("utf-8-sig")
    if "\0" in text or "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(
            "Use plain UTF-8 JUnit XML without declarations of entities or DTDs"
        )
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("Malformed XML") from None
    if tag(root) not in {"testsuite", "testsuites"}:
        raise ValueError("Expected a JUnit testsuite or testsuites")
    return root


def classify(case, signal):
    children = [tag(child) for child in case]
    statuses = [
        case.get(k, "").strip().lower()
        for k in ("status", "result")
        if case.get(k, "").strip()
    ]
    if any(t in RETRIES for t in children) or any(t in RETRIES for t in statuses):
        return "retried"
    verdicts = [child for child in case if tag(child) in OUTCOMES]
    if len(verdicts) > 1:
        return "ambiguous"
    if any(t in NONRUN for t in statuses) or case.get("disabled", "").lower() in {
        "1",
        "true",
    }:
        return "skipped"
    if any(
        t
        not in OUTCOMES
        | {"system-out", "system-err", "properties", "property", "attachments"}
        for t in children
    ):
        return "unknown"
    if not verdicts:
        return "pass" if all(t in COMPLETED for t in statuses) else "unknown"
    outcome = tag(verdicts[0])
    if outcome != "failure":
        return outcome
    if any(t not in {"failed", "failure", "run", "completed"} for t in statuses):
        return "ambiguous"
    # Failure bodies can quote the assertion's source code even for unrelated errors.
    # Use just the message attribute, never stdout, stderr, properties or stack traces.
    message = verdicts[0].get("message", "")
    return "target" if signal in message else "other_failure"


def inspect_run(data, classname, name, signal):
    root = read_xml(data)
    found = []
    other = 0
    for case in root.iter():
        if tag(case) != "testcase":
            continue
        if case.get("classname") == classname and case.get("name") == name:
            found.append(classify(case, signal))
        elif any(tag(x) in {"failure", "error"} for x in case):
            other += 1
    result = "missing" if not found else "duplicate" if len(found) > 1 else found[0]
    return {"outcome": result, "other_failed_cases": other}


def compare(before, after, *, classname, name, signal, min_red=1, min_green=1):
    """before and after are iterables of raw, separate JUnit XML documents."""
    if not all(isinstance(x, str) and x.strip() for x in (classname, name, signal)):
        raise ValueError(
            "Provide an exact classname, test name and nonempty failure marker"
        )
    if any(
        type(n) is not int or not 1 <= n <= MAX_REPORTS for n in (min_red, min_green)
    ):
        raise ValueError("Minimum counts must be positive and at most 200")
    groups = {}
    total = 0
    for key, documents in (("before", before), ("after", after)):
        runs = []
        for doc in documents:
            total += 1
            if total > MAX_REPORTS:
                raise ValueError("Use at most 200 reports total")
            runs.append(inspect_run(doc, classname, name, signal))
        if not runs:
            raise ValueError("Both phases require reports")
        counts = Counter(run["outcome"] for run in runs)
        groups[key] = {"runs": runs, "counts": dict(sorted(counts.items()))}
    first = groups["before"]["counts"]
    last = groups["after"]["counts"]
    gaps = []
    if first.get("target", 0) < min_red:
        gaps.append("need-target-before")
    if set(first) - {"target", "pass"}:
        gaps.append("unclear-before")
    if last.get("target"):
        gaps.append("symptom-still-present")
    if set(last) - {"pass", "target"}:
        gaps.append("unclear-after")
    if last.get("pass", 0) < min_green:
        gaps.append("need-clean-after")
    if any(row["other_failed_cases"] for row in groups["after"]["runs"]):
        gaps.append("other-tests-failing-after")
    return {
        "verdict": "still-reproduces"
        if "symptom-still-present" in gaps
        else "inconclusive"
        if gaps
        else "observed-transition",
        "gaps": gaps,
        **groups,
    }


def load_files(paths, seen):
    for path in paths:
        if not path.is_file():
            raise ValueError("Expected a regular report file")
        stat = path.stat()
        key = (stat.st_dev, stat.st_ino) if stat.st_ino else path.resolve()
        if key in seen:
            raise ValueError("Do not count the same report file twice")
        seen.add(key)
        with path.open("rb") as stream:
            yield stream.read(MAX_BYTES + 1)


def demo():
    prefix = b'<testsuite><testcase classname="test_cart" name="test_quantity">'
    suffix = b"</testcase></testsuite>"

    def fixture(body):
        return prefix + body + suffix

    red = fixture(b'<failure message="quantity duplicated"/>')
    for label, body in [
        ("unrelated", b'<failure message="fixture unavailable"/>'),
        ("skipped", b"<skipped/>"),
        ("same symptom", b'<failure message="quantity duplicated"/>'),
        ("clean", b""),
    ]:
        result = compare(
            [red],
            [fixture(body)],
            classname="test_cart",
            name="test_quantity",
            signal="quantity duplicated",
        )
        print(label, "->", result["verdict"], result["gaps"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("demo")
    cmd = sub.add_parser("check", allow_abbrev=False)
    for phase in ("before", "after"):
        cmd.add_argument(
            "--" + phase, nargs="+", required=True, type=Path, action="extend"
        )
    cmd.add_argument("--classname", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument(
        "--signal",
        required=True,
        help="Non-sensitive literal marker in failure.message",
    )
    cmd.add_argument("--min-red", type=int, default=1)
    cmd.add_argument("--min-green", type=int, default=1)
    args = p.parse_args(argv)
    if args.action == "demo":
        demo()
        return 0
    seen = set()
    try:
        result = compare(
            load_files(args.before, seen),
            load_files(args.after, seen),
            classname=args.classname,
            name=args.name,
            signal=args.signal,
            min_red=args.min_red,
            min_green=args.min_green,
        )
    except (ValueError, OSError) as exc:
        message = (
            "Could not read the test reports"
            if isinstance(exc, (OSError, UnicodeError))
            else str(exc)
        )
        print(message, file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["verdict"] == "observed-transition" else 1


if __name__ == "__main__":
    raise SystemExit(main())
