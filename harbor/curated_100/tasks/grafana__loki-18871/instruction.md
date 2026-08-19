# grafana__loki-18871


Inconsistent naming and structure in dataset type system

The current dataset type system has several naming and structural inconsistencies that make the codebase confusing and harder to maintain:

1. **Confusing enum naming**: The current `VALUE_TYPE_*` enums (like `VALUE_TYPE_BYTE_ARRAY`, `VALUE_TYPE_INT64`) don't clearly distinguish between physical storage types and logical interpretation types.

2. **Misleading method names**: Methods like `ByteArray()` suggest byte arrays specifically, but they're used for general binary data including strings.

3. **Mixed type concepts**: The current `ColumnInfo` structure conflates different aspects of column metadata, making it unclear what represents the physical storage vs logical meaning.

4. **Inconsistent terminology**: Some places use "value type" while others use different terminology for the same concept.

These inconsistencies make the code harder to understand, especially for new contributors, and create potential for bugs when the physical storage type doesn't match the expected logical type.

The type system should clearly separate:
- Physical storage types (how data is actually stored)
- Logical types (how data should be interpreted)
- Column metadata organization

This would make the codebase more maintainable and reduce confusion about data type handling throughout the dataset system.
