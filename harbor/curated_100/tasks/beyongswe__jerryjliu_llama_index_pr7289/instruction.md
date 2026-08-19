# Refactor Core LLM and Embedding Components for Pydantic V2 Compatibility

## Description
The project is adopting Pydantic V2 to align with the broader ecosystem (e.g., LangChain) and to enforce strict schema validation. Currently, the core `LLM` and `BaseEmbedding` abstractions, along with their concrete implementations, are defined as standard Python classes.

This legacy architecture causes integration friction, as the components lack the introspection, validation, and serialization capabilities required by newer tooling. We need to modernize these components to support the Pydantic V2 protocol while preserving the existing public API for text generation and embeddings.

## Current Behavior
The current implementation fails to validate inputs during initialization and lacks serialization support, leading to runtime errors and integration failures.

**1. Silent Validation Failures**
Initializing components with incorrect types does not raise an error immediately, causing issues downstream.
```python
# Example: Passing a string to an integer field
llm = OpenAI(temperature=0.7, max_tokens="100")
# Result: Initialization succeeds silently.
# Expected: ValidationError regarding type mismatch for `max_tokens`.
```

**2. Serialization Incompatibility**
Attempting to export the component configuration using standard Pydantic V2 methods fails.
```python
llm = OpenAI(model="gpt-4")
config = llm.model_dump()
# Result: AttributeError: 'OpenAI' object has no attribute 'model_dump'
```

## Expected Behavior
1.  **Strict Type Enforcement:** Initialization of `LLM` or `Embedding` components must raise validation errors immediately if arguments do not match the expected types.
2.  **Serialization Support:** Components must expose standard Pydantic V2 serialization methods (e.g., `model_dump`, `model_dump_json`) to allow configuration export.
3.  **Backward Compatibility:** The core methods for generating text and embeddings must remain functional and compatible with existing usage patterns.

The repository is at `/workspace/llama_index`, checked out at commit `88bfe2aca4ce9048eedc39cdbcbf1a8b7f839564`.