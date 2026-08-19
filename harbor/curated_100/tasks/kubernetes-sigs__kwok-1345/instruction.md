# kubernetes-sigs__kwok-1345


Customize the number of workers to sync nodes in parallel
### What would you like to be added?

add NodeSyncWorkerParallelism in kwok-contorller to customize number of workers to sync nodes in parallel.

### Why is this needed?

In large-scale cluster stress testing, we use kwok to simulate the following scenario: after a large number of kubelet restarts, there are concurrent requests sent to the apiserver to list pods by node name. 
Currently, the kwok-controller can only simulate a scenario with a concurrency of 1. We hope to add a parameter that allows users to specify the concurrency for the list pods by node name requests to better simulate the real-world scenario of a large number of kubelet restarts.
