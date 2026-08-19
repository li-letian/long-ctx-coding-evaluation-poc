"""
Tests for the Flight halt blocked chunks feature.
Every test should FAIL before fix and PASS after fix.

These tests verify that the React Flight server uses explicit blocked chunk
markers (#) instead of infinite promises when halting a prerender, and that
the Flight client handles them correctly without spurious errors.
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
    passed = "1 passed" in output or "2 passed" in output
    failed = "failed" in output.split("Tests:")[-1] if "Tests:" in output else False
    return passed and not failed, output


class TestHaltBlockedChunks:
    """Test cases verifying that halted Flight references use blocked chunks (#)
    instead of infinite promises, and that the client handles them correctly."""

    def test_halt_unfinished_chunks_inside_suspense(self):
        """Verifies that halted chunks inside Suspense boundaries during a prerender
        abort show fallbacks without causing spurious errors when the stream closes.
        This is the main integration test for the blocked chunk feature."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "will halt unfinished chunks inside Suspense when aborting a prerender",
        )
        assert passed, f"Integration test did not pass. Output:\n{output}"

    def test_blocked_chunk_protocol_emitted_on_halt(self):
        """Verifies that the Flight server emits blocked chunk rows (using the '#'
        marker) when halting, and the client correctly processes them as blocked
        chunks that don't trigger errors on stream close."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "emits blocked chunk markers instead of infinite promises when halting",
        )
        assert passed, f"Blocked chunk protocol test did not pass. Output:\n{output}"

    def test_abort_calls_allready_after_clearing_tasks(self):
        """Verifies that the abort function properly signals allReady after
        clearing abortable tasks, ensuring the prerender resolves correctly."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "abort signals allReady after clearing tasks so prerender resolves",
        )
        assert passed, f"allReady test did not pass. Output:\n{output}"

    def test_halt_with_settled_and_unsettled_components(self):
        """Verifies that when halting a prerender, components that already resolved
        before abort are included in output while unresolved ones show as blocked."""
        passed, output = run_jest_test(
            "packages/react-server-dom-webpack/src/__tests__/ReactFlightDOM-test.js",
            "includes settled components and blocks unsettled ones when halting",
        )
        assert passed, f"Settled vs unsettled test did not pass. Output:\n{output}"
