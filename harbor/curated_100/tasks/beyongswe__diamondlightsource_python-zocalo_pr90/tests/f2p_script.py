import os
import sys
import io
import contextlib
import pytest

def test_go_without_hardcoded_config():
    """
    Test that zocalo.go does not rely on hardcoded Diamond paths.
    When run with --test and no configuration, it should not print an error
    about missing credentials-testing.cfg.
    """
    # Ensure no ZOCALO_CONFIG is set
    os.environ.pop('ZOCALO_CONFIG', None)
    # Import inside test to avoid side effects
    from zocalo.cli import go
    # Capture stdout/stderr while calling run() with appropriate arguments
    # We need to simulate command line arguments
    sys.argv = ['zocalo.go', '--test', '--dry-run', '--no-dcid']
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
        try:
            go.run()
        except SystemExit:
            pass  # expected due to missing required arguments? Let's see.
    output = captured.getvalue()
    # The parent commit would print "Error: ..." about missing config file.
    # We assert that no such error line appears.
    # The error message contains "credentials-testing.cfg"
    assert "credentials-testing.cfg" not in output, \
        f"Hardcoded configuration file referenced in output: {output}"
    # Also ensure no other hardcoded path appears
    assert "/dls_sw/apps/zocalo/secrets/" not in output, \
        f"Hardcoded secrets path referenced: {output}"
    assert "/dls_sw/apps/zocalo/dropfiles" not in output, \
        f"Hardcoded dropfiles path referenced: {output}"

def test_wrap_without_hardcoded_config():
    """
    Similar test for zocalo.wrap.
    """
    os.environ.pop('ZOCALO_CONFIG', None)
    from zocalo.cli import wrap
    sys.argv = ['zocalo.wrap', '--test', '--help']
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
        try:
            wrap.run()
        except SystemExit:
            pass  # help triggers exit
    output = captured.getvalue()
    # The parent commit would load config file and maybe print error?
    # Actually wrap also loads config file before parsing.
    # We'll check for the same hardcoded paths.
    assert "credentials-testing.cfg" not in output, \
        f"Hardcoded configuration file referenced in wrap output: {output}"
    assert "/dls_sw/apps/zocalo/secrets/" not in output, \
        f"Hardcoded secrets path referenced: {output}"

def test_configuration_from_env():
    """
    Test that configuration can be loaded from ZOCALO_CONFIG environment variable.
    """
    import tempfile
    import yaml
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False) as f:
        f.write("version: 1\n")
        f.flush()
        os.environ['ZOCALO_CONFIG'] = f.name
        try:
            from zocalo.configuration import from_file
            zc = from_file()
            assert zc is not None
            assert zc.environments == frozenset()
        finally:
            os.unlink(f.name)
            os.environ.pop('ZOCALO_CONFIG', None)

def test_configuration_storage_plugin():
    """
    Test that storage plugin can be used to set fallback location.
    """
    import yaml
    config_yaml = """
version: 1
storage:
  plugin: storage
  zocalo.go.fallback_location: /tmp/test_fallback
environments:
  test:
    - storage
"""
    from zocalo.configuration import from_string
    zc = from_string(config_yaml)
    zc.activate_environment('test')
    assert zc.storage is not None
    assert zc.storage.get('zocalo.go.fallback_location') == '/tmp/test_fallback'

if __name__ == "__main__":
    sys.exit(pytest.main(["-v", __file__]))