# Enable optimizer support for nested relations with arguments

## Description
We have identified a significant performance regression in the `DjangoOptimizerExtension`. Currently, the optimizer efficiently handles simple nested relationships. However, if a nested field utilizes arguments (such as filters, ordering, or pagination), the optimizer fails to prefetch the data correctly.

Instead of optimizing the fetch, the system falls back to fetching the related data for each parent item individually, resulting in **N+1 queries**.

We aim to implement support for optimizing these nested relations.

**External Dependency Context:**
The current project configuration supports legacy Django versions. We suspect that the ORM capabilities required to efficiently solve this N+1 issue may rely on features introduced in newer Django releases. Please investigate the necessary implementation and, if required, update the project's dependency constraints to drop support for older versions that lack the needed features.

Reference: [https://docs.djangoproject.com/en/5.0/releases/5.0](https://docs.djangoproject.com/en/5.0/releases/5.0)

## Current Behavior
When a GraphQL query requests a nested relationship that includes arguments (e.g., `pagination`, `limit`, or specific filters), the following occurs:

1.  The optimizer successfully fetches the root objects (e.g., `Categories`).
2.  The optimizer discards potential prefetch optimizations for the nested field (e.g., `Products`) because of the presence of arguments.
3.  The backend executes a separate SQL query for every single root object to fetch its children (N+1 issue).
4.  The project currently allows installation with Django versions < 4.2.

**Reproduction Case:**
```graphql
query {
    categories {
        name
        # The presence of arguments here triggers the N+1 behavior
        products(pagination: { limit: 3 }) {
            name
        }
    }
}
```

## Expected Behavior
1.  **Performance:** The optimizer should handle nested fields with arguments efficiently. The query above should result in a constant number of database queries (typically 2: one for categories, one for the filtered/paginated products), regardless of the number of categories returned.
2.  **Compatibility:** If the optimization logic requires modern ORM features, the package configuration should be updated to enforce the appropriate minimum Django version.
3.  **Safety:** While optimization is the goal, ensure that this logic applies safely to standard List/Connection fields.

The repository is at `/workspace/strawberry-django`, checked out at commit `eec919c0d07a3a87b613e500ca73b2e66375fc2b`.