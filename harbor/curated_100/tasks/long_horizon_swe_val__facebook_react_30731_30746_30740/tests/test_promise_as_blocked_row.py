"""
Tests for the Flight infinite promise → halted/blocked row change.
Every test should FAIL before fix and PASS after fix.

This PR changes how unresolved Promises are emitted in React Flight:
- Server: Instead of emitting '$@' (infinite promise), emit a blocked chunk
- Client: Remove the '$@' special case; unflag the '#' blocked row handler
"""
import subprocess
import pytest
import os
import shutil

TESTBED = "/testbed"


def run_jest_test(test_file, test_name, timeout=120):
    """Run a specific jest test in the testbed and return (passed, output)."""
    cmd = (
        f"cd {TESTBED} && node scripts/jest/jest-cli.js "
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


def apply_test_patch():
    """Patch the ReactFlight-test.js to add promise logging verification."""
    test_file = os.path.join(
        TESTBED,
        "packages/react-client/src/__tests__/ReactFlight-test.js",
    )
    with open(test_file, "r") as f:
        content = f.read()

    # Add promise to the console.log call in ServerComponent
    old_log = "console.log('hi', {prop: 123, fn: foo, map: new Map([['foo', foo]])});"
    new_log = (
        "console.log('hi', {\n"
        "        prop: 123,\n"
        "        fn: foo,\n"
        "        map: new Map([['foo', foo]]),\n"
        "        promise: new Promise(() => {}),\n"
        "      });"
    )

    if old_log in content:
        content = content.replace(old_log, new_log)
    # else: might already be patched

    # Add promise assertion after the loggedFn2 checks
    old_assertion_end = "expect(loggedFn2.toString()).toBe(foo.toString());\n\n    expect(ownerStacks).toEqual"
    new_assertion_end = (
        "expect(loggedFn2.toString()).toBe(foo.toString());\n\n"
        "    const promise = mockConsoleLog.mock.calls[0][1].promise;\n"
        "    expect(promise).toBeInstanceOf(Promise);\n"
        "    expect(promise.status).toBe('blocked');\n\n"
        "    expect(ownerStacks).toEqual"
    )

    if "const promise = mockConsoleLog.mock.calls[0][1].promise;" not in content:
        content = content.replace(old_assertion_end, new_assertion_end)

    with open(test_file, "w") as f:
        f.write(content)


class TestPromiseAsBlockedRow:
    """Test cases verifying that unresolved Promises logged via console.log in
    server components are emitted as blocked rows instead of infinite promises."""

    def test_logged_promise_received_as_blocked(self):
        """Verifies that when an unresolved Promise is included in a console.log
        call in a server component, the client receives it as a blocked promise
        (status === 'blocked') rather than an infinite promise that never resolves."""
        apply_test_patch()
        passed, output = run_jest_test(
            "packages/react-client/src/__tests__/ReactFlight-test.js",
            "replays logs, but not onError logs",
        )
        assert passed, f"Promise blocked row test did not pass. Output:\n{output}"
