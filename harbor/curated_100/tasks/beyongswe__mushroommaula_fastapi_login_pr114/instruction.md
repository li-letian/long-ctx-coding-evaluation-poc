# Support Pydantic V2 while maintaining V1 compatibility

## Description
After upgrading the environment to include Pydantic V2, the library has started emitting numerous warnings. We need to ensure the codebase is compatible with Pydantic V2 to clear these logs.

It is required that the library supports **both** Pydantic V1 and Pydantic V2 simultaneously, as we cannot drop support for V1 yet.

## Current Behavior
When running the library in an environment where Pydantic V2 is installed, the application runs but logs extensive `DeprecationWarning` messages during initialization and usage.

## Expected Behavior
1. The library should be compatible with Pydantic V2 without emitting deprecation warnings.
2. Support for Pydantic V1 must be maintained.
3. The test suite should pass cleanly in environments with either Pydantic V1 or V2.

The repository is at `/workspace/fastapi_login`, checked out at commit `eb50ed4f528c28d15816166634d7ba3024484f84`.