# pinterest__ktlint-2087


# pinterest__ktlint-2087


# pinterest__ktlint-2087


Repeat format step until no more errors are found which can be auto-corrected
The order in which rules are executed can be influences with `Rule.VisitorModifier`. Now the network or rule execution dependencies get more complex, it becomes difficult to find that single order of rules which always resolves all format errors in a single trip. This is confusing for users of kltint.

If format finds any lint violations in a file that can be autocorrected, it should automatically rerun format on that file before returning the lint violations of the last format run. To prevent that a set of rules cause an infinite rerun of the format, no more than  3 reruns will be executed before returning the results.
