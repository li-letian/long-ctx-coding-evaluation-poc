"""
Tests that the scheduler has virtual process_marker() and process_next_initial_record()
methods that subclasses can override.

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest

# Compile against source directories (patched by solve.sh), not build output copies.
INCLUDE_DIRS = [
    "-I/testbed/clients/drcachesim/scheduler",
    "-I/testbed/clients/drcachesim/common",
    "-I/testbed/clients/drcachesim/reader",
]


def compile_cpp(tmp_path, filename, code):
    """Helper to compile a C++ snippet and return the result."""
    cpp_file = tmp_path / filename
    cpp_file.write_text(code)
    return subprocess.run(
        ["g++", "-std=c++17", "-fsyntax-only"] + INCLUDE_DIRS + [str(cpp_file)],
        capture_output=True, text=True, timeout=60
    )


class TestProcessMarkerVirtual:
    """Test cases verifying the new virtual methods exist and can be overridden."""

    def test_process_marker_overridable(self, tmp_path):
        """Verify that a subclass can override process_marker()."""
        result = compile_cpp(tmp_path, "test_pm.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class my_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    using typename base::output_ordinal_t;
protected:
    void
    process_marker(input_info_t &input, output_ordinal_t output,
                   trace_marker_type_t marker_type, uintptr_t marker_value) override
    {
        base::process_marker(input, output, marker_type, marker_value);
    }
};
template class my_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"process_marker override failed to compile.\nstderr: {result.stderr}"

    def test_process_next_initial_record_overridable(self, tmp_path):
        """Verify that a subclass can override process_next_initial_record()."""
        result = compile_cpp(tmp_path, "test_pnir.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class my_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
protected:
    bool
    process_next_initial_record(input_info_t &input, RecordType record,
                                bool &found_filetype, bool &found_timestamp) override
    {
        return base::process_next_initial_record(input, record,
                                                  found_filetype, found_timestamp);
    }
};
template class my_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"process_next_initial_record override failed to compile.\nstderr: {result.stderr}"

    def test_both_methods_overridable_together(self, tmp_path):
        """Verify that both virtual methods can be overridden in the same subclass."""
        result = compile_cpp(tmp_path, "test_both.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class my_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    using typename base::output_ordinal_t;
protected:
    bool
    process_next_initial_record(input_info_t &input, RecordType record,
                                bool &found_filetype, bool &found_timestamp) override
    {
        return base::process_next_initial_record(input, record,
                                                  found_filetype, found_timestamp);
    }

    void
    process_marker(input_info_t &input, output_ordinal_t output,
                   trace_marker_type_t marker_type, uintptr_t marker_value) override
    {
        base::process_marker(input, output, marker_type, marker_value);
    }
};
template class my_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"Both overrides failed to compile.\nstderr: {result.stderr}"

    def test_process_marker_callable_from_subclass(self, tmp_path):
        """Verify process_marker can be called from within a subclass method."""
        result = compile_cpp(tmp_path, "test_callable.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    using typename base::output_ordinal_t;
protected:
    void test_call_process_marker(input_info_t &input, output_ordinal_t output) {
        // Directly call the base process_marker from a protected context.
        this->process_marker(input, output, TRACE_MARKER_TYPE_SYSCALL, 0);
    }
    bool test_call_process_next_initial_record(input_info_t &input, RecordType record) {
        // Directly call the base process_next_initial_record.
        bool ft = false, ts = false;
        return this->process_next_initial_record(input, record, ft, ts);
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"Method call from subclass failed.\nstderr: {result.stderr}"
