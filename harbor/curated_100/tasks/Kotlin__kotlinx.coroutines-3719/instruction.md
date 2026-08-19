# Kotlin__kotlinx.coroutines-3719


# Kotlin__kotlinx.coroutines-3719


# Kotlin__kotlinx.coroutines-3719


`SharedFlow.toList(mutableList)`: difference behavior between 1.6.4 vs 1.7.0-Beta
Sometimes, I use this method to write simple test on SharedFlow.
Version 1.6.4 works well.
Since 1.7.0-Beta, this method is deprecated and the implementation seem be wrong

```kotlin
val acc = MutableList()
val job = scope.launch(start = Undispatched) {
  sharedFlow.toList(acc)
}

// later...

job.cancel()
assertContentEquals(
 expected = ...,
 actual = acc
)
```

IMO, the correct impl. is `SharedFlow.toList(acc) = (this as Flow).toList(acc)`
