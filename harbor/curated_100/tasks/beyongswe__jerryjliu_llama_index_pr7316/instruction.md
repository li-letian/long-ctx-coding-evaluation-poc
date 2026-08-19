# Enable serialization for legacy Service Context components

## Context
We are currently standardizing the `ServiceContext` ecosystem to support serialization (to/from methods) and uniform validation. This is part of an ongoing migration effort to move the codebase to Pydantic.

## Current Limitations
While parts of the system have been updated, several Service Context objects—specifically `MockLLMPredictor` and related service components—are still implemented as standard Python classes. This prevents them from being serialized or validated consistently with the rest of the library.

## Task
Refactor the remaining Service Context components to align with the new Pydantic-based architecture.

## Requirements
*   **Serialization:** The objects must support serialization and configuration management.
*   **Compatibility:** Maintain the existing public interface and usage patterns ("zero impact on actual usage").
*   **Verification:** Ensure the test suite passes. You may need to adjust existing tests to accommodate initialization changes required by the new model structure.

The repository is at `/workspace/llama_index`, checked out at commit `dc5f07d5e831dc88bcc4f7fc7d991b93a0bacf10`.