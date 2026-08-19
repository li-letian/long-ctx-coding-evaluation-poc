# micropython__micropython-18074


math.pow() function doesn't handle NaN cases according to Python standards

The current implementation of `math.pow()` in MicroPython doesn't properly handle several edge cases involving NaN (Not a Number) values that should conform to Python's behavior:

1. `pow(1.0, float('nan'))` should return `1.0` but currently returns `nan`
2. `pow(float('nan'), 0.0)` should return `1.0` but currently returns `nan`
3. `pow(base, float('nan'))` should return `nan` for any other base value

According to Python documentation and IEEE 754 standards:
- `pow(1, y)` should always return 1 for any y, even NaN
- `pow(x, 0)` should always return 1 for any x, even NaN
- `pow(x, NaN)` should return NaN for any other x

This inconsistency can cause issues in mathematical computations and breaks compatibility with standard Python behavior.

Example demonstrating the issue:
```python
import math
print(math.pow(1.0, float('nan')))  # Should be 1.0, currently nan
print(math.pow(float('nan'), 0.0))  # Should be 1.0, currently nan
print(math.pow(2.0, float('nan')))  # Should be nan
```

This affects ports that enable the math module and should be fixed to maintain Python compatibility.
