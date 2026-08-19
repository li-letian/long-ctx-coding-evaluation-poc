# pinterest__ktlint-1849


# pinterest__ktlint-1849


# pinterest__ktlint-1849


A type with multiple annotations inside a TypeArgumentList is not formatted correctly
Code below:
```
data class FooRequestDto(
    val data: List<@Valid @NotNull FooDto>,
)
```

is formatted as:
```
data class FooRequestDto(
    val data: List<@Valid @NotNull
    FooDto,>,
)
```

KtLint: 0.47.1

_Originally posted by @Vadgyik in https://github.com/pinterest/ktlint/issues/673#issuecomment-1351480443_
