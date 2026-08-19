# rust-analyzer__rust-analyzer-1657


Make it possible to ignore directories
For example by reading `.gitignore`. I have a project which contains a full rust-lang/rust checkout in a subdirectory. I would like that to be ignored by ra, because I don't edit it anyway, and it takes a lot of time to index it. (Especially because it does contain artifacts from a `./x.py test` run. Those are several files for every single test file.)

Update(12min later): Currently indexing `src/llvm-project`.
