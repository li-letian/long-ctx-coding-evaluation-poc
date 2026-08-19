# Bump jiter dependency and fix static analysis errors

## Description
We are performing maintenance on the project dependencies. The `jiter` package needs to be updated to ensure the project uses version `0.6.1` or newer.

Additionally, the static analysis workflow is currently failing. Type checkers are reporting errors involving `pydantic.Field` imports. These issues need to be resolved to ensure the build passes.

## Reproduction Script
```python
# 1. Check dependency constraints
import importlib.metadata

try:
    # Currently resolves to older versions (e.g. 0.5.x)
    print("jiter version:", importlib.metadata.version("jiter"))
except importlib.metadata.PackageNotFoundError:
    print("jiter not installed")

# 2. Run type checking
# Expected to fail with errors related to pydantic.Field
# $ pyright instructor/
```

## Actual Behavior
- The project configuration allows `jiter` versions `< 0.6.1`.
- Static analysis fails with errors regarding `pydantic` imports.

## Expected Behavior
- `jiter` dependency is pinned to `>=0.6.1`.
- Static analysis (Pyright/Mypy) completes without errors.

The repository is at `/workspace/instructor`, checked out at commit `efabcf5f677032e6529b9cafdc185bd25ad0b371`.