"""
Tests for the new unscheduled-input drmemtrace support:
 - TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE
 - TRACE_MARKER_TYPE_SYSCALL_SCHEDULE
 - TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest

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


class TestUnscheduledMarkerTypes:
    """Verify the new marker type enum values exist in trace_entry.h."""

    def test_syscall_unschedule_marker_exists(self, tmp_path):
        """Verify TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE is defined."""
        result = compile_cpp(tmp_path, "test_unsched.cpp", """
#include "trace_entry.h"
using namespace dynamorio::drmemtrace;
static_assert(TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE > 0,
              "TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE must exist");
""")
        assert result.returncode == 0, \
            f"SYSCALL_UNSCHEDULE not found.\nstderr: {result.stderr}"

    def test_syscall_schedule_marker_exists(self, tmp_path):
        """Verify TRACE_MARKER_TYPE_SYSCALL_SCHEDULE is defined."""
        result = compile_cpp(tmp_path, "test_sched.cpp", """
#include "trace_entry.h"
using namespace dynamorio::drmemtrace;
static_assert(TRACE_MARKER_TYPE_SYSCALL_SCHEDULE > 0,
              "TRACE_MARKER_TYPE_SYSCALL_SCHEDULE must exist");
""")
        assert result.returncode == 0, \
            f"SYSCALL_SCHEDULE not found.\nstderr: {result.stderr}"

    def test_syscall_arg_timeout_marker_exists(self, tmp_path):
        """Verify TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT is defined."""
        result = compile_cpp(tmp_path, "test_timeout.cpp", """
#include "trace_entry.h"
using namespace dynamorio::drmemtrace;
static_assert(TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT > 0,
              "TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT must exist");
""")
        assert result.returncode == 0, \
            f"SYSCALL_ARG_TIMEOUT not found.\nstderr: {result.stderr}"

    def test_all_three_markers_distinct(self, tmp_path):
        """Verify all three new markers have distinct values."""
        result = compile_cpp(tmp_path, "test_distinct.cpp", """
#include "trace_entry.h"
using namespace dynamorio::drmemtrace;
static_assert(TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE != TRACE_MARKER_TYPE_SYSCALL_SCHEDULE,
              "UNSCHEDULE and SCHEDULE must be different");
static_assert(TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE != TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT,
              "UNSCHEDULE and ARG_TIMEOUT must be different");
static_assert(TRACE_MARKER_TYPE_SYSCALL_SCHEDULE != TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT,
              "SCHEDULE and ARG_TIMEOUT must be different");
""")
        assert result.returncode == 0, \
            f"Markers not distinct.\nstderr: {result.stderr}"


class TestInputInfoUnscheduledFields:
    """Verify the new fields in input_info_t for unscheduled state."""

    def test_unscheduled_field_exists(self, tmp_path):
        """Verify input_info_t has a bool 'unscheduled' field."""
        result = compile_cpp(tmp_path, "test_unsched_field.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    void check(input_info_t &info) {
        bool val = info.unscheduled;
        info.unscheduled = !val;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"'unscheduled' field not found.\nstderr: {result.stderr}"

    def test_skip_next_unscheduled_field_exists(self, tmp_path):
        """Verify input_info_t has a bool 'skip_next_unscheduled' field."""
        result = compile_cpp(tmp_path, "test_skip_field.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    void check(input_info_t &info) {
        bool val = info.skip_next_unscheduled;
        info.skip_next_unscheduled = !val;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"'skip_next_unscheduled' field not found.\nstderr: {result.stderr}"

    def test_syscall_timeout_arg_field_exists(self, tmp_path):
        """Verify input_info_t has a uint64_t 'syscall_timeout_arg' field."""
        result = compile_cpp(tmp_path, "test_timeout_field.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    void check(input_info_t &info) {
        uint64_t val = info.syscall_timeout_arg;
        info.syscall_timeout_arg = val + 1;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"'syscall_timeout_arg' field not found.\nstderr: {result.stderr}"


class TestUnscheduledQueueAndMethods:
    """Verify new scheduler methods and data members for unscheduled support."""

    def test_scale_blocked_time_method_exists(self, tmp_path):
        """Verify scale_blocked_time() method exists and is callable."""
        result = compile_cpp(tmp_path, "test_scale.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    void check() {
        uint64_t result = this->scale_blocked_time(1000);
        (void)result;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"scale_blocked_time not found.\nstderr: {result.stderr}"

    def test_eof_or_idle_takes_bool_parameter(self, tmp_path):
        """Verify eof_or_idle() now requires a bool hold_sched_lock parameter."""
        result = compile_cpp(tmp_path, "test_eof_idle.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::output_ordinal_t;
    void check(output_ordinal_t output) {
        this->eof_or_idle(output, false);
        this->eof_or_idle(output, true);
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"eof_or_idle(output, bool) not found.\nstderr: {result.stderr}"

    def test_process_marker_handles_new_types(self, tmp_path):
        """Verify process_marker can be called with new marker types."""
        result = compile_cpp(tmp_path, "test_pm_new.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    using typename base::output_ordinal_t;
protected:
    void
    process_marker(input_info_t &input, output_ordinal_t output,
                   trace_marker_type_t marker_type, uintptr_t marker_value) override
    {
        // Call base for all known types including new ones.
        base::process_marker(input, output, marker_type, marker_value);
        // Verify the new types are valid enum values.
        switch (marker_type) {
        case TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE:
        case TRACE_MARKER_TYPE_SYSCALL_SCHEDULE:
        case TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT:
            break;
        default:
            break;
        }
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"process_marker with new types failed.\nstderr: {result.stderr}"
