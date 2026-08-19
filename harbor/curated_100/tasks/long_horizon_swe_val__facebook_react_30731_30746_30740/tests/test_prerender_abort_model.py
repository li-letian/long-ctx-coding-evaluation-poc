"""
Tests for the refined prerender halting model.
Every test should FAIL before fix and PASS after fix.

This PR changes the model of halting a prerender:
- Removes the separate halt() function; abort() now handles both render and prerender
- Introduces createPrerenderRequest() with a type field (PRERENDER vs RENDER)
- When aborting a prerender, unfinished rows are simply omitted (never delivered)
  instead of being sent as blocked chunks
- Abort reasons are now logged via onError during prerender abort
"""
import subprocess
import pytest

TESTBED = "/testbed"


def run_jest_test(test_file, test_name, timeout=120):
    """Run a specific jest test in the testbed and return (passed, output)."""
    cmd = (
        f"cd {TESTBED} && node scripts/jest/jest-cli.js "
        f"-r experimental "
        f"{test_file} "
        f"-t {repr(test_name)} "
        f"2>&1"
    )
    result = subprocess.run(
        ["bash", "-c", cmd],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    output = result.stdout + result.stderr
    passed = "1 passed" in output or "2 passed" in output or "3 passed" in output
    failed = "failed" in output.split("Tests:")[-1] if "Tests:" in output else False
    return passed and not failed, output


class TestPrerenderAbortModel:
    """Test cases verifying the refined prerender abort model where abort reasons
    are logged and unfinished rows are omitted rather than sent as blocked chunks."""

    def test_prerender_abort_logs_errors_via_onerror(self):
        """Verifies that when a prerender is aborted with a reason, the abort reason
        is now reported through the onError callback. Previously with halt(), abort
        reasons were silently swallowed during prerender."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "does not propagate abort reasons errors when aborting a prerender",
        )
        assert passed, f"Prerender abort error logging test did not pass. Output:\n{output}"

    def test_prerender_abort_omits_unfinished_chunks(self):
        """Verifies that when aborting a prerender, the abort reason is logged
        via onError and unfinished chunks are omitted (never delivered) rather
        than being sent as blocked chunks or error chunks."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "will halt unfinished chunks inside Suspense when aborting a prerender",
        )
        assert passed, f"Prerender halt chunks test did not pass. Output:\n{output}"
