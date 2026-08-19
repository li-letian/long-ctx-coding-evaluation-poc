# apache__arrow-47183


ArrayStatistics.distinct_count should support both exact and approximate values

Currently, the `ArrayStatistics.distinct_count` field only supports exact integer values (`int64_t`). However, in real-world scenarios, especially when working with large datasets or data sources like Parquet files, distinct count statistics are often approximate (e.g., using HyperLogLog or other probabilistic algorithms).

The current implementation limits the usefulness of this field because:

1. Many data sources provide approximate distinct counts as floating-point values
2. There's no way to distinguish between exact and approximate counts
3. Users cannot leverage approximate distinct count statistics from external sources

For example, when reading Parquet files that contain approximate distinct count statistics, these values cannot be properly represented in Arrow's `ArrayStatistics` structure.

**Expected behavior:**
- `distinct_count` should support both exact (`int64_t`) and approximate (`double`) values
- There should be a way to determine whether a distinct count is exact or approximate
- The C GLib bindings should expose appropriate APIs to access both types of values

**Current behavior:**
- `distinct_count` only accepts `int64_t` values
- No distinction between exact and approximate counts
- Approximate distinct counts from external sources cannot be represented
