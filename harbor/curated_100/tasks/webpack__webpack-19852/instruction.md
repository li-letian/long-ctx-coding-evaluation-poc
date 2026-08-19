# webpack__webpack-19852


Remove deprecated `experiments.layers` feature

The `experiments.layers` feature has been marked as deprecated and should be removed from webpack. This experimental feature was introduced to enable module layers functionality, but it's no longer needed and should be cleaned up.

Currently, the layers experiment:
- Is defined in the experiments configuration with a default value of `false`
- Has validation checks that throw errors when layer-related options are used without the experiment enabled
- Is passed through various parts of the compilation pipeline
- Has CLI support and type definitions

The removal should include:
- Removing the `layers` option from `ExperimentsCommon` interface
- Removing validation checks that require `experiments.layers` to be enabled
- Cleaning up the `layers` parameter from `NormalModuleFactory` constructor
- Updating default configuration to no longer set the layers experiment
- Removing CLI options and test cases that depend on this experiment

This is part of the ongoing effort to clean up deprecated experimental features and simplify the webpack configuration surface.
