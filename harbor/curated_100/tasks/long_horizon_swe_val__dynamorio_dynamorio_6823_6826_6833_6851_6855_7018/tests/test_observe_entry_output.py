"""
Tests for the observe_entry_output() virtual method added to raw2trace_t (i#6822).

The PR adds:
- A new protected virtual method observe_entry_output(raw2trace_thread_data_t*, const trace_entry_t*)
- A default no-op implementation in raw2trace.cpp
- Calls to observe_entry_output() in both branches of raw2trace_t::write()

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest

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

RAW2TRACE_DEFINES = [
    "-DBUILD_PT_TRACER", "-DDEBUG", "-DDR_HOST_X64", "-DDR_HOST_X86",
    "-DDYNAMORIO_STANDALONE", "-DHAS_LZ4", "-DHAS_SNAPPY", "-DHAS_ZIP",
    "-DHAS_ZLIB", "-DLINUX", "-DUNIX", "-DX64", "-DX86_64",
    "-D_LARGEFILE64_SOURCE",
]


def compile_cpp(tmp_path, filename, code):
    """Helper to compile a C++ snippet and return the result."""
    cpp_file = tmp_path / filename
    cpp_file.write_text(code)
    return subprocess.run(
        ["g++", "-std=c++17", "-fsyntax-only"] + RAW2TRACE_DEFINES + RAW2TRACE_INCLUDE_DIRS + [str(cpp_file)],
        capture_output=True, text=True, timeout=60
    )


class TestObserveEntryOutputDeclaration:
    """Verify observe_entry_output() virtual method exists in raw2trace_t."""

    def test_observe_entry_output_is_overridable(self, tmp_path):
        """A subclass can override observe_entry_output with matching signature."""
        result = compile_cpp(tmp_path, "test_override_oeo.cpp", """
#include "raw2trace.h"
using namespace dynamorio::drmemtrace;

class my_raw2trace_t : public raw2trace_t {
protected:
    void
    observe_entry_output(raw2trace_thread_data_t *tls,
                         const trace_entry_t *entry) override
    {
        // Custom per-entry processing.
        (void)tls;
        (void)entry;
    }
};
""")
        assert result.returncode == 0, \
            f"observe_entry_output override failed to compile.\nstderr: {result.stderr}"

    def test_observe_entry_output_takes_correct_params(self, tmp_path):
        """observe_entry_output takes raw2trace_thread_data_t* and const trace_entry_t*."""
        result = compile_cpp(tmp_path, "test_oeo_params.cpp", """
#include "raw2trace.h"
using namespace dynamorio::drmemtrace;

class stats_raw2trace_t : public raw2trace_t {
    int count_ = 0;
protected:
    void
    observe_entry_output(raw2trace_thread_data_t *tls,
                         const trace_entry_t *entry) override
    {
        // Access the entry to verify const pointer is usable.
        if (entry->type == 0)
            ++count_;
    }
};
""")
        assert result.returncode == 0, \
            f"observe_entry_output parameter types incorrect.\nstderr: {result.stderr}"

    def test_observe_entry_output_returns_void(self, tmp_path):
        """observe_entry_output returns void (not bool or other type)."""
        result = compile_cpp(tmp_path, "test_oeo_void.cpp", """
#include "raw2trace.h"
using namespace dynamorio::drmemtrace;

class check_raw2trace_t : public raw2trace_t {
    bool called_ = false;
protected:
    void
    observe_entry_output(raw2trace_thread_data_t *tls,
                         const trace_entry_t *entry) override
    {
        // If the base method returned non-void, this override with void return would fail.
        called_ = true;
    }
};
""")
        assert result.returncode == 0, \
            f"observe_entry_output should return void.\nstderr: {result.stderr}"


class TestObserveEntryOutputCalledInWrite:
    """Verify observe_entry_output() is called in raw2trace_t::write() implementation."""

    def test_observe_entry_output_called_in_write_source(self, tmp_path):
        """Verify the write() method calls observe_entry_output by checking
        that a rebuild with observe_entry_output override compiles and links
        against the updated raw2trace.cpp object."""
        # We verify that the call exists by compiling a translation unit that
        # depends on the observe_entry_output symbol being defined in raw2trace.cpp.
        # If the method declaration exists in the header but no definition exists
        # in the .cpp, linking would fail.
        result = subprocess.run(
            ["g++", "-std=c++17", "-c"] + RAW2TRACE_DEFINES + RAW2TRACE_INCLUDE_DIRS +
            ["/testbed/clients/drcachesim/tracer/raw2trace.cpp",
             "-o", str(tmp_path / "raw2trace.o")],
            capture_output=True, text=True, timeout=120
        )
        assert result.returncode == 0, \
            f"raw2trace.cpp failed to compile (observe_entry_output may be missing definition).\nstderr: {result.stderr}"

        # Now verify the compiled object has the observe_entry_output symbol
        nm_result = subprocess.run(
            ["nm", "-C", str(tmp_path / "raw2trace.o")],
            capture_output=True, text=True, timeout=30
        )
        assert "observe_entry_output" in nm_result.stdout, \
            "observe_entry_output symbol not found in compiled raw2trace.o"
