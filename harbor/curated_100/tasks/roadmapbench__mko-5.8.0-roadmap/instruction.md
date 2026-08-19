# TypeScript ORM Collection and Upsert Enhancement Roadmap

## Overview

This library is a TypeScript ORM for Node.js based on Data Mapper, Unit of Work, and Identity Map patterns, supporting multiple SQL and NoSQL database backends. Its development is progressively enriching the developer experience by closing gaps between low-level database primitives and high-level collection APIs.

---

## Goals

Our primary goal is to bring the `Collection` class — the core managed-relationship abstraction — closer to the `Array` prototype by adding utility methods that developers expect from any iterable container. Currently, working with loaded collections requires manually converting to an array via `getItems()` before performing common operations like filtering or indexing; we plan to eliminate that friction.

In parallel, we aim to introduce fine-grained control over the upsert mechanism (`em.upsert` / `em.upsertMany`). The current implementation automatically selects conflict resolution fields (preferring the primary key, then the first unique property), which breaks down for entities with generated primary keys (e.g., UUID v7) where the PK should not be part of the conflict clause. The new options will give developers explicit control over which fields define uniqueness, what happens on conflict, and which fields get merged or excluded. Additionally, `em.upsertMany` will gain batch processing support.

Beyond these two main efforts, we also plan to add query annotation capabilities to the QueryBuilder — both standard SQL comments and optimizer hint comments — and consolidate several per-query configuration options (identity map disabling, result caching) into global settings.

The following capabilities are planned for this release:

- **Target 1: Collection Helper Methods** — Extend the collection classes with Array-like utility methods for search, iteration, and transformation
- **Target 2: Fine-grained Upsert Control** — Allow explicit control over conflict resolution fields, merge behavior, and batch processing in upsert operations
- **Target 3: Query Builder Comments and Hints** — Add support for SQL comments and optimizer hint comments on queries
- **Target 4: Global Configuration and Discovery Options** — Introduce global settings for identity map management, result caching, transaction behavior, and entity discovery validation

---

## Target 1: Collection Helper Methods

The ORM's `Collection` class (and its base class `ArrayCollection`) currently provides basic operations like `add`, `remove`, `count`, `contains`, and `getItems`. Developers frequently need to perform search, filter, map, and reduce operations on loaded collections, but must first convert to a plain array. We plan to add Array-like helpers directly on the collection classes so that these operations can be performed without intermediate conversion.

A typical usage after implementation would look like:

```
// find the first item matching a predicate
const tag = book.tags.find(t => t.name === 'typescript');

// map items to a derived array
const names = book.tags.map(t => t.name);

// index a collection into a dictionary by a key property
const configMap = user.config.indexBy('key');
// => { option1: { id: 5, key: 'option1', value: 'Value 1' }, ... }

// index with a value selector
const configValues = user.config.indexBy('key', 'value');
// => { option1: 'Value 1', option2: 'Value 2', ... }
```

### Requirements

1. **`find(cb)` method** — Returns the first element for which the callback returns `true`, or `undefined` if no match is found.
   - Signature: `find(cb: (item: T, index: number) => boolean): T | undefined`
   - The callback receives each item and its zero-based index
   - Must be defined on the base `ArrayCollection` class
   - The managed `Collection` subclass must override it to check that the collection is initialized before delegating to the base implementation

2. **`map(mapper)` method** — Transforms each element using the provided mapper function and returns an array of results.
   - Signature: `map<R>(mapper: (item: T, index: number) => R): R[]`
   - The mapper receives each item and its zero-based index
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

3. **`filter(cb)` method** — Returns an array of elements for which the callback returns `true`.
   - Signature: `filter(cb: (item: T, index: number) => boolean): T[]`
   - The callback receives each item and its zero-based index
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

4. **`reduce(cb, initial?)` method** — Folds the collection into a single accumulated value.
   - Signature: `reduce<R>(cb: (obj: R, item: T, index: number) => R, initial?: R): R`
   - The callback receives the accumulator, the current item, and its zero-based index
   - If `initial` is not provided, the default initial value is `{} as R`
   - Defined on `ArrayCollection` only; no `Collection` override is needed

5. **`exists(cb)` method** — Tests whether at least one element satisfies the predicate.
   - Signature: `exists(cb: (item: T) => boolean): boolean`
   - Returns `true` as soon as a matching element is found (short-circuits)
   - Note: unlike `find`, `filter`, and `map`, the callback does NOT receive an index parameter
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

6. **`isEmpty()` method** — Returns `true` if the collection contains zero elements.
   - Signature: `isEmpty(): boolean`
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

7. **`slice(start?, end?)` method** — Extracts a contiguous portion of the collection as a plain array.
   - Signature: `slice(start?: number, end?: number): T[]`
   - `start` defaults to `0`; `end` defaults to the collection's size
   - Follows standard slice semantics: elements from index `start` (inclusive) up to `end` (exclusive)
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

8. **`indexBy(key)` and `indexBy(key, valueKey)` methods** — Maps the collection items to a dictionary keyed by a property of each item.
   - One-argument form: `indexBy<K1 extends keyof T>(key: K1): Record<T[K1] & PropertyKey, T>` — values are the full entity objects
   - Two-argument form: `indexBy<K1 extends keyof T, K2 extends keyof T>(key: K1, valueKey: K2): Record<T[K1] & PropertyKey, T[K2]>` — values are the specified property of each entity
   - If multiple items share the same key, only the **first** one is kept (subsequent duplicates are ignored)
   - Defined on `ArrayCollection`; `Collection` overrides with initialization check

---

## Target 2: Fine-grained Upsert Control

The EntityManager's `upsert()` and `upsertMany()` methods currently auto-detect which fields to use for conflict resolution (preferring the primary key, then the first unique property with a value). This approach fails for entities with generated primary keys (e.g., UUID) where the PK value is set via a property initializer but should not be used for conflict matching. Developers need explicit control over which fields define the conflict clause, what action to take on conflict, and which fields to include or exclude from the merge.

After implementation, a typical usage would look like:

```
// Upsert with explicit conflict fields and selective merge
const [a1, a2, a3] = await em.upsertMany(Author, [data1, data2, data3], {
  onConflictFields: ['email'],
  onConflictAction: 'merge',
  onConflictExcludeFields: ['id'],
});
```

### Requirements

1. **`UpsertOptions<Entity>` interface** — A new options type for `em.upsert()`, extending the existing insert/update options (minus the `upsert` flag) with four new fields:
   - `onConflictFields?: (keyof Entity)[]` — Manually specify which entity properties form the `ON CONFLICT (...)` clause, overriding the default auto-detection logic
   - `onConflictAction?: 'ignore' | 'merge'` — Choose between `DO NOTHING` (`'ignore'`) and `DO UPDATE SET ...` (`'merge'`). When omitted, defaults to merge behavior
   - `onConflictMergeFields?: (keyof Entity)[]` — Whitelist: only these fields appear in the `DO UPDATE SET` clause. Mutually exclusive with `onConflictExcludeFields`
   - `onConflictExcludeFields?: (keyof Entity)[]` — Blacklist: these fields are excluded from the `DO UPDATE SET` clause; all other non-unique data fields are merged
   - This interface should be exported from the driver interfaces module alongside existing option types

2. **`UpsertManyOptions<Entity>` interface** — Extends `UpsertOptions<Entity>` with:
   - `batchSize?: number` — Splits large `upsertMany` calls into chunks of this size; defaults to the global `batchSize` configuration

3. **`em.upsert()` signature update** — The third parameter's type changes from the basic insert/update options to `UpsertOptions<Entity>`. When `onConflictFields` is provided, it overrides the default unique field detection. When `onConflictAction` is `'ignore'`, the returned entity must reflect the current database state (not the data passed in), since no merge occurred.

4. **`em.upsertMany()` signature update** — The third parameter's type changes to `UpsertManyOptions<Entity>`. When `batchSize` is provided, the operation is split into chunks that are processed sequentially.

5. **Upsert field resolution behavior** — The upsert options interact as follows to determine which fields are merged and which are returned:
   - When `onConflictMergeFields` is provided, only the listed fields are updated on conflict; all other data fields should be retrievable from the database state
   - When `onConflictExcludeFields` is provided, those fields are excluded from the merge and all remaining non-unique data fields are updated; the excluded fields' actual database values should be reflected in the returned entity
   - When `onConflictAction` is `'ignore'`, no fields are merged and the returned entity must contain the existing database values for all fields

6. **QueryBuilder `onConflict()` property name mapping** — The existing `onConflict(fields)` method must map entity property names to database column names using the entity metadata, so that properties like `age` are correctly translated to column names like `current_age` when building the SQL conflict clause.

---

## Target 3: Query Builder Comments and Hints

Database administrators and performance engineers need the ability to annotate SQL queries with comments for logging, tracing, and optimizer hinting. Standard SQL comments (`/* ... */`) appear before the query and are useful for identifying queries in logs. Optimizer hint comments (`/*+ ... */`) are placed after the SELECT keyword and are used by MySQL, Oracle, and various database proxies to influence query execution plans.

After implementation, a typical usage would look like:

```
const qb = em.createQueryBuilder(Author)
  .comment('request-id: abc-123')
  .hintComment('NO_INDEX_MERGE()')
  .where({ ... });
// SQL: /* request-id: abc-123 */ select /*+ NO_INDEX_MERGE() */ `e0`.* from ...
```

### Requirements

1. **`comment(comment)` method on QueryBuilder** — Prepends a standard SQL comment to the generated query.
   - Signature: `comment(comment: string | string[]): this`
   - Accepts a single string or an array of strings
   - Multiple calls accumulate comments; each comment produces a separate `/* ... */` block before the query
   - Comments only apply to SELECT queries; for non-SELECT queries (UPDATE, DELETE, INSERT), `comment()` calls are silently ignored

2. **`hintComment(comment)` method on QueryBuilder** — Adds an optimizer hint comment after the query's action keyword (e.g., after `SELECT`).
   - Signature: `hintComment(comment: string | string[]): this`
   - Accepts a single string or an array of strings
   - Multiple hint comments are joined with a space inside a single `/*+ ... */` block
   - Hint comments only apply to SELECT queries; for non-SELECT queries, `hintComment()` calls are silently ignored

3. **`FindOptions` and `CountOptions` integration** — Add two new optional fields to both `FindOptions` and `CountOptions`:
   - `comments?: string | string[]` — Passed through to the underlying QueryBuilder's `comment()` method
   - `hintComments?: string | string[]` — Passed through to the underlying QueryBuilder's `hintComment()` method

---

## Target 4: Global Configuration and Discovery Options

Several per-query options are commonly set to the same value across all queries in an application. We plan to promote them to global configuration, while still allowing per-query overrides.

### Requirements

1. **Global `disableIdentityMap` option** — Add a top-level `disableIdentityMap?: boolean` option to the ORM configuration.
   - When set to `true`, all `find()` and `findOne()` calls automatically fork the EntityManager (as if `disableIdentityMap: true` were passed per-query)
   - Per-query `disableIdentityMap` option takes precedence: passing `disableIdentityMap: false` explicitly on a query overrides the global `true` setting

2. **Global `resultCache` option** — Extend the existing `resultCache` configuration object with a new `global` field:
   - Type: `boolean | number | [string, number]`
   - When set (truthy), all queries automatically use result caching with the specified expiration
   - A numeric value specifies expiration in milliseconds
   - Per-query `cache` option takes precedence over the global setting

3. **`TransactionOptions.clear` option** — Add a `clear?: boolean` field to `TransactionOptions`.
   - When `em.transactional()` forks the EntityManager, it currently always passes `clear: false` to preserve the parent EM's identity map state
   - With this option, passing `clear: true` makes the forked EM start with an empty identity map

4. **`discovery.checkDuplicateEntities` option** — Add a `checkDuplicateEntities?: boolean` field to the discovery configuration.
   - Defaults to `true` (existing behavior)
   - When set to `false`, the metadata validator skips both duplicate class name and duplicate table name checks during entity discovery
   - This is useful when multiple entity classes intentionally share the same table name (e.g., in multi-schema setups)
   - The `MetadataValidator.validateDiscovered()` method gains a fourth parameter `checkDuplicateEntities` (default `true`)

---

## Completion Criteria

- All new Collection helper methods are available on `ArrayCollection` and (where specified) overridden on `Collection` with initialization checks
- `UpsertOptions` and `UpsertManyOptions` interfaces are exported and accepted by `em.upsert()` / `em.upsertMany()`
- QueryBuilder `comment()` and `hintComment()` methods produce correct SQL output
- Global configuration options (`disableIdentityMap`, `resultCache.global`, `discovery.checkDuplicateEntities`) are accepted at init time and respected at runtime
- Existing APIs remain backward compatible — all changes are additive or use optional parameters with sensible defaults
