# denoland__deno-28593


Add support for lazy loading of statically analyzable dynamic imports

Currently, Deno eagerly loads all dynamic imports during the module graph building phase, even when they're statically analyzable (e.g., `import('./module.js')` with a string literal). This can lead to unnecessary network requests and slower startup times, especially in scenarios where:

1. The dynamic import might be conditionally executed
2. The application has many dynamic imports that aren't immediately needed
3. Users want faster startup times when not type checking

For example, consider this code:
```typescript
console.log('Here');
if (someCondition) {
  const module = await import('./heavy-module.js');
}
console.log('Done');
```

Currently, Deno will download and process `heavy-module.js` even before the first `console.log` executes, regardless of whether `someCondition` is true.

It would be beneficial to have an option to defer loading these statically analyzable dynamic imports until they're actually executed at runtime, similar to how other runtimes handle dynamic imports. This should be an opt-in feature since it could potentially change the order of semver specifier resolution.

The feature should:
- Only apply when not running with type checking (since dynamic imports might be needed for type analysis)
- Be configurable via both CLI flag and config file
- Maintain backward compatibility by being disabled by default
- Include appropriate warnings about potential behavior changes
