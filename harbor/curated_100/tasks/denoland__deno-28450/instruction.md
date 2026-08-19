# denoland__deno-28450


Node.js package TypeScript version-specific type exports not working

Deno is not properly resolving TypeScript version-specific type exports from Node.js packages. When a package.json uses conditional exports with TypeScript version ranges (like `types@<4.8`, `types@>5.0`), Deno ignores these conditions and falls back to the default `types` export.

This means that packages that provide different type definitions for different TypeScript versions cannot work correctly with Deno, as users always get the fallback types instead of the version-appropriate ones.

**Example package.json:**
```json
{
  "exports": {
    ".": {
      "types@<4.8": "./types-4.8.d.ts",
      "types@>5.0": "./types-expected.d.ts", 
      "types": "./types-fallback.d.ts",
      "import": "./index.js"
    }
  }
}
```

**Expected behavior:** Deno should resolve to `types-expected.d.ts` when using TypeScript 5.x

**Actual behavior:** Deno resolves to `types-fallback.d.ts` regardless of TypeScript version

This affects packages in the Node.js ecosystem that use this feature to provide better type compatibility across different TypeScript versions.
