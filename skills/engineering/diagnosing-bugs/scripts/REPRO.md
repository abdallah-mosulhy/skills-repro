# Reproduction evidence

This independent extension to [diagnosing-bugs](../SKILL.md) answers one question. Did the **same test** show the **reported symptom** before the change and run clean afterward?

[العربية](REPRO.ar.md) · [Python checker](repro_check.py) · [Regression suite](test_repro_check.py)

## Try it locally

Run `python repro_check.py demo` with Python 3.10+. The four simulated comparisons cover a different failure, a skip, the same symptom and a pass. Only the last one shows a clean transition.

## Collect comparable reports

1. Record the user's goal, trigger, observed behavior and expected result locally. Choose a test that exercises that specific path. Keep fixtures, test version and environment comparable.
2. Put a distinctive, non-sensitive marker into the failing assertion. Use a marker unique to that symptom, for example `CART_DUPLICATE_QUANTITY`. Ensure your runner preserves the marker in the JUnit `failure` element's `message` attribute.
3. Save a distinct report per run. With [pytest](https://docs.pytest.org/en/stable/how-to/output.html), a sample invocation before editing the application is `python -m pytest test_cart.py --junitxml=before.xml`. Record the actual exit and inspect the failure. After editing, run the same test and use `--junitxml=after.xml`. Keep test reports private.
4. Read the exact `classname` and `name` from the report, including parameter suffixes. Run the checker from this directory, using the paths to your reports.

```sh
python repro_check.py check --before before.xml --after after.xml \
  --classname test_cart --name test_quantity --signal CART_DUPLICATE_QUANTITY
```

For an intermittent symptom, collect multiple original and post-change runs. Choose minimums before looking at the results.

```sh
python repro_check.py check --before b1.xml b2.xml b3.xml --after a1.xml a2.xml a3.xml \
  --classname test_cart --name test_quantity --signal CART_DUPLICATE_QUANTITY \
  --min-red 2 --min-green 3
```

Both minimums default to one. The same physical file cannot count twice. Copied files are not independent evidence. The checker cannot establish the provenance of reports.

## Read the result

| Exit | Verdict | Interpretation |
| ---: | --- | --- |
| 0 | `observed-transition` | Enough matching failures before, every after run clean for this test, minimum passes met, no other recorded testcase errors or failures after |
| 1 | `still-reproduces` | The target signal appeared in at least one after run |
| 1 | `inconclusive` | Evidence missing, contradictory, unrelated or insufficient |
| 2 | Input problem | Check arguments, report paths and format |

The JSON lists outcomes in argument order and per-phase counts. It omits test names, paths, markers and XML content. A different failure, missing case, duplicate identity, retry record, skip or error prevents a clean result. Clean baseline attempts are allowed alongside the required reproductions. The tool also flags explicit failures or errors in other post-change testcases.

## Limits

- Supply local UTF-8 JUnit XML under `testsuite` or `testsuites`. Maximum 8 MiB per file, 200 files total. DTDs and entity declarations are rejected. Use trusted test artifacts.
- JUnit dialects vary. The tool recognizes common failure, error and skip children and [Surefire retry elements](https://maven.apache.org/surefire/maven-surefire-plugin/examples/rerun-failing-tests.html). Unknown child elements on the target are held for review. Suite counters are ignored.
- The match is literal, case sensitive and limited to `failure.message`. It cannot infer meaning from logs, stack traces or test source, or recognize hidden retries and unexpected passes that a runner reports as ordinary passes.
- A passing test can be weakened or disconnected. Inspect the regression test, retain runner exit statuses, rerun the original scenario and check the complete suite. An observed transition cannot prove a fix or rule out intermittent recurrence.

Run `python -m unittest -v test_repro_check.py` for 19 offline checks. The checker was also exercised against fresh pytest 9.2.0 XML for a target failure, unrelated failure, skip and pass. These are program checks. We have not measured agent behavior.

The [original skill](https://github.com/mattpocock/skills/tree/main/skills/engineering/diagnosing-bugs) is by Matt Pocock. Independent changes by Abdallah Mosulhy. MIT.
