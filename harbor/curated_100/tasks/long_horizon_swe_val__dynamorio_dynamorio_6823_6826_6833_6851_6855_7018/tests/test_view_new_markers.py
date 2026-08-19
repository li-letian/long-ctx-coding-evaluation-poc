"""
Tests that the drmemtrace view tool handles the 3 new unscheduled-related markers:
 - TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE
 - TRACE_MARKER_TYPE_SYSCALL_SCHEDULE
 - TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT

The test recompiles view.cpp and checks that the compiled object contains
the expected output strings for each new marker type, proving the switch
statement handles them (rather than falling through to the default case).

Every test should FAIL before fix and PASS after fix.
"""
import subprocess
import pytest


VIEW_SRC = "/testbed/clients/drcachesim/tools/view.cpp"

# Compile flags extracted from the cmake build system
CXX_DEFINES = [
    "-DBUILD_PT_TRACER", "-DDEBUG", "-DDR_HOST_X64", "-DDR_HOST_X86",
    "-DDYNAMORIO_STANDALONE", "-DHAS_LZ4", "-DHAS_SNAPPY", "-DHAS_ZIP",
    "-DHAS_ZLIB", "-DLINUX", "-DUNIX", "-DX64", "-DX86_64",
    "-D_LARGEFILE64_SOURCE",
]

CXX_INCLUDES = [
    "-I/testbed/build",
    "-I/testbed/third_party/zlib/contrib/minizip/..",
    "-I/testbed/build/cmake/../include",
    "-I/testbed/build/ext/include",
    "-I/testbed/clients/drcachesim/simulator",
    "-I/testbed/clients/drcachesim/common",
    "-I/testbed/clients/drcachesim/reader",
    "-I/testbed/clients/drcachesim/tracer",
    "-I/testbed/clients/drcachesim/scheduler",
    "-I/testbed/clients/drcachesim",
]

CXX_FLAGS = [
    "-m64", "-fno-strict-aliasing", "-funsigned-char",
    "-fno-stack-protector", "-fvisibility=internal",
    "-std=c++11", "-g3", "-fno-omit-frame-pointer",
    "-fno-builtin-strcmp",
    "-Wno-unused-but-set-variable", "-Wno-stringop-truncation",
    "-Wno-format-truncation", "-Wno-stringop-overflow",
]


def compile_view_to_object(tmp_path):
    """Compile view.cpp to an object file and return the path."""
    obj_file = tmp_path / "view.o"
    cmd = (
        ["g++", "-c", "-o", str(obj_file)]
        + CXX_FLAGS
        + CXX_DEFINES
        + CXX_INCLUDES
        + [VIEW_SRC]
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, (
        f"Failed to compile view.cpp.\nstderr: {result.stderr}"
    )
    return obj_file


def get_strings(obj_path):
    """Extract printable strings from an object file."""
    result = subprocess.run(
        ["strings", str(obj_path)],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, f"strings command failed: {result.stderr}"
    return result.stdout


class TestViewNewMarkers:
    """Test that view.cpp handles the 3 new unscheduled-related marker types."""

    @pytest.fixture(scope="class")
    def view_strings(self, tmp_path_factory):
        """Compile view.cpp once and extract strings for all tests."""
        tmp = tmp_path_factory.mktemp("view_build")
        obj = compile_view_to_object(tmp)
        return get_strings(obj)

    def test_syscall_unschedule_marker_handled(self, view_strings):
        """Verify view.cpp outputs specific text for SYSCALL_UNSCHEDULE marker."""
        assert "current thread going unscheduled" in view_strings, (
            "view.cpp does not handle TRACE_MARKER_TYPE_SYSCALL_UNSCHEDULE — "
            "expected output string 'current thread going unscheduled' not found"
        )

    def test_syscall_schedule_marker_handled(self, view_strings):
        """Verify view.cpp outputs specific text for SYSCALL_SCHEDULE marker."""
        assert "re-schedule thread" in view_strings, (
            "view.cpp does not handle TRACE_MARKER_TYPE_SYSCALL_SCHEDULE — "
            "expected output string 're-schedule thread' not found"
        )

    def test_syscall_arg_timeout_marker_handled(self, view_strings):
        """Verify view.cpp outputs specific text for SYSCALL_ARG_TIMEOUT marker."""
        assert "syscall timeout arg" in view_strings, (
            "view.cpp does not handle TRACE_MARKER_TYPE_SYSCALL_ARG_TIMEOUT — "
            "expected output string 'syscall timeout arg' not found"
        )
