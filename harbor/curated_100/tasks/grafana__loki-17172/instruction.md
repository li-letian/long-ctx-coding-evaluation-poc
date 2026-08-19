# grafana__loki-17172


Update gopsutil dependency to fix linting issues and improve code quality

The current version of `github.com/shirou/gopsutil/v4` (v4.25.2) contains several linting violations that are flagged by our CI/CD pipeline:

- Use of underscored variable names (`per_out` instead of `perOut`)
- Unused function parameters not marked with underscore prefix
- Long if-else chains that could be refactored to switch statements
- Missing revive directives for intentionally named types/constants

These linting issues are causing our build quality gates to fail and need to be resolved. The gopsutil library has released version 4.25.3 which appears to address these code quality concerns.

Additionally, we should ensure that any testing utilities are properly available for our test suite, as there may be missing helper functions for handling platform-specific "not implemented" errors in tests.

**Environment:**
- Go version: 1.21+
- Current gopsutil version: v4.25.2
- Target gopsutil version: v4.25.3

**Expected behavior:**
- All linting checks should pass
- Code should follow Go best practices
- No functional changes to CPU information gathering
