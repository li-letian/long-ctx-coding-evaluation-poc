"""
Tests for the start-unscheduled support (i#6822):
- process_next_initial_record() takes bool& (output) parameters
- record_type_is_non_marker_header() method added
- instrs_pre_read field replaces recorded_in_schedule in input_info_t
- get_instr_ordinal() method added to scheduler
- last_cpuid_ field added to reader_t
- process_marker_additionally() renamed to process_marker() in raw2trace

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest

SCHEDULER_INCLUDE_DIRS = [
    "-I/testbed/clients/drcachesim/scheduler",
    "-I/testbed/clients/drcachesim/common",
    "-I/testbed/clients/drcachesim/reader",
]

RAW2TRACE_INCLUDE_DIRS = [
    "-I/testbed/build",
    "-I/testbed/build/cmake/../include",
    "-I/testbed/build/ext/include",
    "-I/testbed/clients/drcachesim/common",
    "-I/testbed/clients/drcachesim/reader",
    "-I/testbed/clients/drcachesim/tracer",
    "-I/testbed/clients/drcachesim/scheduler",
    "-I/testbed/clients/drcachesim",
]


def compile_cpp(tmp_path, filename, code, includes=None):
    """Helper to compile a C++ snippet and return the result."""
    if includes is None:
        includes = SCHEDULER_INCLUDE_DIRS
    cpp_file = tmp_path / filename
    cpp_file.write_text(code)
    return subprocess.run(
        ["g++", "-std=c++17", "-fsyntax-only"] + includes + [str(cpp_file)],
        capture_output=True, text=True, timeout=60
    )


class TestProcessNextInitialRecordRefParams:
    """Verify process_next_initial_record() takes bool& parameters."""

    def test_override_with_bool_ref_params(self, tmp_path):
        """The base signature uses bool& so overriding with bool& must compile."""
        result = compile_cpp(tmp_path, "test_ref_override.cpp", """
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
        found_filetype = true;
        found_timestamp = true;
        return base::process_next_initial_record(input, record,
                                                  found_filetype, found_timestamp);
    }
};
template class my_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"process_next_initial_record with bool& override failed.\nstderr: {result.stderr}"


class TestRecordTypeIsNonMarkerHeader:
    """Verify record_type_is_non_marker_header() method exists."""

    def test_non_marker_header_method_exists(self, tmp_path):
        """Verify record_type_is_non_marker_header is callable on scheduler."""
        result = compile_cpp(tmp_path, "test_non_marker.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    void check(RecordType record) {
        bool result = this->record_type_is_non_marker_header(record);
        (void)result;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"record_type_is_non_marker_header not found.\nstderr: {result.stderr}"


class TestInstrsPreReadField:
    """Verify instrs_pre_read field in input_info_t."""

    def test_instrs_pre_read_exists(self, tmp_path):
        """Verify input_info_t has int instrs_pre_read field."""
        result = compile_cpp(tmp_path, "test_pre_read.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    void check(input_info_t &info) {
        int val = info.instrs_pre_read;
        info.instrs_pre_read = val + 1;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"instrs_pre_read field not found.\nstderr: {result.stderr}"


class TestGetInstrOrdinal:
    """Verify get_instr_ordinal() method exists on scheduler."""

    def test_get_instr_ordinal_exists(self, tmp_path):
        """Verify get_instr_ordinal(input_info_t&) method is callable."""
        result = compile_cpp(tmp_path, "test_get_instr_ord.cpp", """
#include "scheduler.h"
using namespace dynamorio::drmemtrace;

template <typename RecordType, typename ReaderType>
class test_scheduler_t : public scheduler_tmpl_t<RecordType, ReaderType> {
    using base = scheduler_tmpl_t<RecordType, ReaderType>;
    using typename base::input_info_t;
    void check(input_info_t &input) {
        uint64_t ord = this->get_instr_ordinal(input);
        (void)ord;
    }
};
template class test_scheduler_t<memref_t, reader_t>;
""")
        assert result.returncode == 0, \
            f"get_instr_ordinal method not found.\nstderr: {result.stderr}"


class TestLastCpuidField:
    """Verify last_cpuid_ field in reader_t."""

    def test_last_cpuid_field_exists(self, tmp_path):
        """Verify reader_t has a uint64_t last_cpuid_ protected member."""
        result = compile_cpp(tmp_path, "test_last_cpuid.cpp", """
#include "reader.h"
using namespace dynamorio::drmemtrace;

class test_reader_t : public reader_t {
public:
    test_reader_t() {}
    bool init() override { return true; }
    trace_entry_t *read_next_entry() override { return nullptr; }
    std::string get_stream_name() const override { return ""; }
    void check() {
        uint64_t val = last_cpuid_;
        last_cpuid_ = val + 1;
    }
};
""")
        assert result.returncode == 0, \
            f"last_cpuid_ field not found in reader_t.\nstderr: {result.stderr}"


class TestRaw2TraceProcessMarkerRename:
    """Verify process_marker_additionally() renamed to process_marker() in raw2trace."""

    def test_process_marker_method_exists(self, tmp_path):
        """Verify raw2trace_t has process_marker() virtual method (renamed from process_marker_additionally)."""
        code = """
#include "raw2trace.h"
using namespace dynamorio::drmemtrace;

// Use a derived class to verify the protected process_marker method exists
// and can be overridden (confirming the rename from process_marker_additionally).
class test_raw2trace_t : public raw2trace_t {
protected:
    bool
    process_marker(raw2trace_thread_data_t *tdata,
                   trace_marker_type_t marker_type, uintptr_t marker_val,
                   byte *&buf, DR_PARAM_OUT bool *flush_decode_cache) override
    {
        // Just verify the override compiles - we never instantiate this.
        return true;
    }
};
"""
        cpp_file = tmp_path / "test_pm_rename.cpp"
        cpp_file.write_text(code)

        defines = [
            "-DBUILD_PT_TRACER", "-DDEBUG", "-DDR_HOST_X64", "-DDR_HOST_X86",
            "-DDYNAMORIO_STANDALONE", "-DHAS_LZ4", "-DHAS_SNAPPY", "-DHAS_ZIP",
            "-DHAS_ZLIB", "-DLINUX", "-DUNIX", "-DX64", "-DX86_64",
            "-D_LARGEFILE64_SOURCE",
        ]
        result = subprocess.run(
            ["g++", "-std=c++17", "-fsyntax-only"] + defines + RAW2TRACE_INCLUDE_DIRS + [str(cpp_file)],
            capture_output=True, text=True, timeout=60
        )
        assert result.returncode == 0, \
            f"process_marker not found in raw2trace_t.\nstderr: {result.stderr}"
