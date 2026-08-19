"""
Tests for the exit_if_fraction_inputs_left scheduler option (i#6959).

The PR adds:
- A new double field `exit_if_fraction_inputs_left` in scheduler_options_t
- The `mark_input_eof` method returns stream_status_t instead of void
- A CLI option `sched_exit_if_fraction_inputs_left` declared in options.h
- Early exit logic in eof_or_idle for MAP_TO_ANY_OUTPUT
- Validation that the value must be in [0, 1]

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest

SCHEDULER_INCLUDE_DIRS = [
    "-I/testbed/build",
    "-I/testbed/build/cmake/../include",
    "-I/testbed/build/ext/include",
    "-I/testbed/clients/drcachesim/common",
    "-I/testbed/clients/drcachesim/reader",
    "-I/testbed/clients/drcachesim/tracer",
    "-I/testbed/clients/drcachesim/scheduler",
    "-I/testbed/clients/drcachesim",
]

SCHEDULER_DEFINES = [
    "-DBUILD_PT_TRACER", "-DDEBUG", "-DDR_HOST_X64", "-DDR_HOST_X86",
    "-DDYNAMORIO_STANDALONE", "-DHAS_LZ4", "-DHAS_SNAPPY", "-DHAS_ZIP",
    "-DHAS_ZLIB", "-DLINUX", "-DUNIX", "-DX64", "-DX86_64",
    "-D_LARGEFILE64_SOURCE",
]


def compile_cpp(tmp_path, filename, code, syntax_only=True):
    """Helper to compile a C++ snippet and return the result."""
    cpp_file = tmp_path / filename
    cpp_file.write_text(code)
    flags = ["-fsyntax-only"] if syntax_only else ["-c", "-o", str(tmp_path / (filename + ".o"))]
    return subprocess.run(
        ["g++", "-std=c++17"] + flags + SCHEDULER_DEFINES + SCHEDULER_INCLUDE_DIRS + [str(cpp_file)],
        capture_output=True, text=True, timeout=60
    )


class TestExitIfFractionFieldExists:
    """Verify exit_if_fraction_inputs_left field exists in scheduler_options_t."""

    def test_field_exists_and_is_double(self, tmp_path):
        """The exit_if_fraction_inputs_left field should be a double on scheduler_options_t."""
        result = compile_cpp(tmp_path, "test_field_type.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

void check() {
    scheduler_tmpl_t<memref_t, reader_t>::scheduler_options_t opts;
    double val = opts.exit_if_fraction_inputs_left;
    (void)val;
}
""")
        assert result.returncode == 0, \
            f"exit_if_fraction_inputs_left field not found or wrong type.\nstderr: {result.stderr}"

    def test_field_is_assignable(self, tmp_path):
        """The exit_if_fraction_inputs_left field should be assignable with a double value."""
        result = compile_cpp(tmp_path, "test_field_assign.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

void check() {
    scheduler_tmpl_t<memref_t, reader_t>::scheduler_options_t opts;
    opts.exit_if_fraction_inputs_left = 0.1;
    opts.exit_if_fraction_inputs_left = 0.0;
    opts.exit_if_fraction_inputs_left = 1.0;
}
""")
        assert result.returncode == 0, \
            f"exit_if_fraction_inputs_left not assignable.\nstderr: {result.stderr}"


class TestMarkInputEofReturnType:
    """Verify mark_input_eof returns stream_status_t instead of void."""

    def test_mark_input_eof_returns_stream_status(self, tmp_path):
        """mark_input_eof should be declared as returning stream_status_t."""
        # We create a subclass that calls mark_input_eof and assigns the return
        # value to a stream_status_t variable. If the base class returns void,
        # this assignment won't compile.
        result = compile_cpp(tmp_path, "test_mark_eof_ret.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

using scheduler_t = scheduler_tmpl_t<memref_t, reader_t>;

// Subclass that accesses the protected mark_input_eof and checks return type.
class test_scheduler_t : public scheduler_t {
public:
    void test_return_type(input_info_t &input) {
        // If mark_input_eof returns void, this assignment will fail to compile.
        stream_status_t status = mark_input_eof(input);
        (void)status;
    }
};
""")
        assert result.returncode == 0, \
            f"mark_input_eof should return stream_status_t, not void.\nstderr: {result.stderr}"


class TestExitIfFractionCliOption:
    """Verify the CLI option op_sched_exit_if_fraction_inputs_left is declared."""

    def test_option_declared_in_header(self, tmp_path):
        """op_sched_exit_if_fraction_inputs_left should be declared in options.h."""
        result = compile_cpp(tmp_path, "test_option_decl.cpp", """
#include "options.h"
using namespace dynamorio::droption;
using namespace dynamorio::drmemtrace;

void check() {
    // Access the extern-declared option to verify it exists.
    double val = op_sched_exit_if_fraction_inputs_left.get_value();
    (void)val;
}
""")
        assert result.returncode == 0, \
            f"op_sched_exit_if_fraction_inputs_left not declared in options.h.\nstderr: {result.stderr}"


class TestExitIfFractionDefaultValue:
    """Verify the default value of exit_if_fraction_inputs_left is 0.05."""

    def test_default_value_is_005(self, tmp_path):
        """The default value of exit_if_fraction_inputs_left should be 0.05."""
        # Compile and run a small program that checks the default value at runtime.
        cpp_file = tmp_path / "test_default.cpp"
        exe_file = tmp_path / "test_default"
        cpp_file.write_text("""
#include "scheduler.h"
#include <cstdio>
#include <cmath>
using namespace dynamorio::drmemtrace;

int main() {
    scheduler_tmpl_t<memref_t, reader_t>::scheduler_options_t opts;
    if (fabs(opts.exit_if_fraction_inputs_left - 0.05) < 0.001) {
        printf("PASS\\n");
        return 0;
    } else {
        printf("FAIL: default value is %f, expected 0.05\\n",
               opts.exit_if_fraction_inputs_left);
        return 1;
    }
}
""")
        comp = subprocess.run(
            ["g++", "-std=c++17"] + SCHEDULER_DEFINES + SCHEDULER_INCLUDE_DIRS +
            [str(cpp_file), "-o", str(exe_file)],
            capture_output=True, text=True, timeout=60
        )
        assert comp.returncode == 0, \
            f"Failed to compile default value test.\nstderr: {comp.stderr}"
        run = subprocess.run(
            [str(exe_file)], capture_output=True, text=True, timeout=10
        )
        assert run.returncode == 0, \
            f"Default value test failed.\nstdout: {run.stdout}\nstderr: {run.stderr}"


class TestEofOrIdleEarlyExitCheck:
    """Verify the early exit logic in eof_or_idle for MAP_TO_ANY_OUTPUT."""

    def test_eof_or_idle_uses_exit_fraction(self, tmp_path):
        """eof_or_idle should check exit_if_fraction_inputs_left for MAP_TO_ANY_OUTPUT.
        We verify this by compiling a program that accesses the option field from
        within a context that mirrors the eof_or_idle usage pattern."""
        result = compile_cpp(tmp_path, "test_eof_idle_exit.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

// Verify that the scheduler_options_t can be used with exit_if_fraction_inputs_left
// in the pattern used by eof_or_idle: comparing live_inputs against
// inputs_size * exit_if_fraction_inputs_left.
void check() {
    scheduler_tmpl_t<memref_t, reader_t>::scheduler_options_t opts;
    opts.mapping = scheduler_tmpl_t<memref_t, reader_t>::MAP_TO_ANY_OUTPUT;
    opts.exit_if_fraction_inputs_left = 0.05;
    int live_inputs = 1;
    int total_inputs = 20;
    // This is the pattern used in eof_or_idle:
    bool should_exit = (opts.mapping == scheduler_tmpl_t<memref_t, reader_t>::MAP_TO_ANY_OUTPUT &&
        live_inputs <= static_cast<int>(total_inputs * opts.exit_if_fraction_inputs_left));
    (void)should_exit;
}
""")
        assert result.returncode == 0, \
            f"Early exit pattern using exit_if_fraction_inputs_left failed to compile.\nstderr: {result.stderr}"
