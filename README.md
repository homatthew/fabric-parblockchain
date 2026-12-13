# fabric-parblockchain

A Spring 2020 research project at the UCSB Distributed Systems Lab: can Hyperledger Fabric 1.4.7 stop wasting work on transactions that are going to fail?

**Status: finished.** The 2020 version had some missing pieces. The orderer half has since been filled in and tested at the block cutter, not on a live network.

## The problem

Fabric executes transactions, orders them into blocks, then validates them. If a transaction read a key that an earlier transaction in the block wrote, it fails validation after the network has already signed, ordered and shipped it. When many clients update the same few keys, most of a block can be wasted.

## The plan

1. **Endorser:** remember recently touched keys and flag conflicting transactions before they are signed.
2. **Orderer:** drop transactions that cannot succeed, and reorder the rest so reads come before writes.
3. **Parallel execution**, as in ParBlockchain. This was never started, so the repo name promises more than it delivers.

## Results

These numbers come from 20,000 synthetic SmallBank-style transactions sent through the real block cutter, with 100 transactions per block and 10,000 accounts. "Before" is the 2020 version, where conflict detection was not yet active.

| Contention (Zipf) | Valid per block, before | Valid per block, after | Total valid, before | Total valid, after |
|---|---|---|---|---|
| 1.01 | 69.8 | 99.9 | 13,952 | 14,291 |
| 1.20 | 50.1 | 99.4 | 10,011 | 10,439 |
| 1.50 | 28.6 | 99.4 | 5,712 | 6,463 |

Blocks stop carrying doomed transactions, but only 2–13% more transactions succeed. Most conflicts are two updates to the same key, and no ordering saves both.

This is not a throughput result. It counts conflicts within a block and ignores stale reads across blocks, signatures, networking and consensus.

## What is still missing

- Clients are told `SUCCESS` for transactions the orderer later drops.
- The endorser cache needs a rewrite.
- There is no live benchmark. The Caliper configuration in `benchmarks/` is from 2020 and has not been revived.

## Running the tests

Fabric 1.4 predates Go modules, so it has to live in a `GOPATH`. This works with Go 1.22:

```sh
git clone -b earlyAbort https://github.com/homatthew/fabric "$(go env GOPATH)/src/github.com/hyperledger/fabric"
cd "$(go env GOPATH)/src/github.com/hyperledger/fabric"
GO111MODULE=off go test -v -run 'Conflict|SmallBank' ./orderer/common/blockcutter
```

## Where things are

- `fabric`: submodule of [`homatthew/fabric`](https://github.com/homatthew/fabric/tree/earlyAbort), branch `earlyAbort`
  - `orderer/common/blockcutter/blockcutter.go`: conflict detection and reordering
  - `core/endorser/endorser.go`: the unfinished endorser cache
- `benchmarks/caliper`: 2020 Caliper setup
- `benchmarks/saarlandbm`: benchmark from the Fabric++ authors

## Related work

Before or during this project:

- [ParBlockchain](https://arxiv.org/abs/1902.01457) (2019): orders first, then executes using a dependency graph
- [Fabric++](https://bigdata.uni-saarland.de/publications/mod485-sharma.pdf) (2019, [code](https://github.com/sh-ankur/fabric)): reordering and early aborts; the closest ancestor of this code
- [XOX Fabric](https://arxiv.org/abs/1906.11229) (2019): handling contention on hot keys
- [FastFabric](https://arxiv.org/abs/1901.00910) (2019, [code](https://github.com/cgorenflo/fabric)): scaling Fabric to 20,000 transactions per second
- [FabricSharp](https://arxiv.org/abs/2003.10064) (March 2020): aborts unserializable transactions before ordering
- [Pipelined Execution and Sparse Peers](https://arxiv.org/abs/2003.05113) (March 2020): faster validation and commit

Later, on the endorser cache idea:

- [Early Detection for MVCC Conflicts in Hyperledger Fabric](https://arxiv.org/abs/2301.06181) (2023)
- [Performance Optimization of High-Conflict Transactions](https://arxiv.org/abs/2407.19732) (2024): explains why per-peer caches can disagree

## License

Hyperledger Project source code files are made available under the Apache License, Version 2.0 (Apache-2.0). Hyperledger Project documentation files are made available under the [Creative Commons Attribution 4.0 International License](http://creativecommons.org/licenses/by/4.0/).
