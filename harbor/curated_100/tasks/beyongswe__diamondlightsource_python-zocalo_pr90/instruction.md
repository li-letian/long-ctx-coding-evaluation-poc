# zocalo fails on non-DLS systems due to hardcoded configuration paths

## Description
`zocalo` currently relies on hardcoded filesystem paths (e.g., `/dls_sw/apps/zocalo/secrets/credentials-testing.cfg`) for its configuration. This causes immediate failures when running command-line tools like `zocalo.go` on systems that do not replicate the Diamond Light Source directory structure (see issues #16 and #17).

We need to replace these hardcoded lookups with a modular configuration system that allows the application to run in different environments.

Additionally, this new configuration system must be compatible with recent changes in the upstream `workflows` library regarding plugin mechanisms. Please refer to [DiamondLightSource/python-workflows#52](https://github.com/DiamondLightSource/python-workflows/pull/52) for the relevant context and ensure the new loader handles these components correctly.

## Steps to Reproduce / Logs
Attempting to run `zocalo` tools on a standard installation fails with `FileNotFoundError` or `workflows.Error` due to the missing hardcoded files.

To resolve this, the following Python script must execute successfully. Currently, it fails with `ImportError` because the module does not exist.

```python
import zocalo.configuration

# Sample configuration
config_payload = """
version: 1

environments:
  live:
    - my-storage-settings

my-storage-settings:
  plugin: storage
  site_name: "Local Development Site"
"""

try:
    # This currently fails
    zc = zocalo.configuration.from_string(config_payload)
    zc.activate_environment("live")
    print(f"Success! Loaded site: {zc.storage['site_name']}")
except ImportError:
    print("FAIL: zocalo.configuration module is missing.")
except Exception as e:
    print(f"FAIL: {e}")
```

## Expected Behavior
1.  The provided reproduction script runs successfully, printing the "Success!" message.
2.  The `zocalo` CLI tools no longer crash due to missing `/dls_sw/` paths when a valid configuration is provided.
3.  The configuration system correctly handles the plugin structure implied by the reproduction script and the linked upstream `workflows` context.

The repository is at `/workspace/python-zocalo`, checked out at commit `e8189b78f204c4ccd0372dff7759da607eb6f343`.