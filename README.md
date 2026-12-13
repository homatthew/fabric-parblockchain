# fabric-parblockchain

A Spring 2020 student research project at the UCSB Distributed Systems Lab on stopping Hyperledger Fabric from wasting work on transactions that will fail validation because of key conflicts.

The 2020 version had some missing pieces. Those pieces are now filled in and tested on a live Fabric 2.5.16 network.

**Net benefit:** when Fabric is overloaded and many transactions fight over the same keys, it commits 28% to 43% more valid transactions per second, and the full transactions that reach a block only to fail drop by at least 77%. When Fabric is not overloaded, throughput stays the same.

## The problem and the two ideas

Fabric executes a transaction, endorses it, orders it into a block, and only then validates whether an earlier transaction changed a key it read. When many clients hit the same keys, the network burns time signing, ordering, and shipping transactions that are already doomed.

This repo pairs two changes:

1. **Orderer reordering and early abort**, adapted from [Fabric++](https://bigdata.uni-saarland.de/publications/mod485-sharma.pdf): before cutting a block, the orderer reorders transactions so reads precede writes and rejects doomed ones. Each rejected transaction is replaced with a header-only stub so the peer still records a failure and the client gets an answer.
2. **Endorser cache:** a cache on one peer rejects proposals that read a key with an uncommitted write. An endorsed write holds its key for 100 ms. Once the transaction is submitted, the hold lasts until it commits, up to 5 seconds.

## What comes from ParBlockchain

[ParBlockchain](https://arxiv.org/abs/1902.01457) starts from the observation that Fabric finds conflicts too late, after the work is done. Its orderers work out which transactions in a block conflict, record that as a dependency graph, and send the graph along with the block. Each application has its own executor nodes, which follow the graph: conflicting transactions run in order, and the rest run in parallel.

| ParBlockchain | This project |
|---|---|
| Orderers find conflicts inside a block | Same idea, using the read and write sets Fabric already attaches to each transaction |
| The dependency graph tells executors what can run in parallel | The graph is used inside the orderer to put reads before writes and reject what cannot be saved |
| Transactions run after ordering, so conflicts wait their turn | Transactions still run before ordering, as in Fabric, so some conflicts have to be rejected |
| Each application has its own executors | Not built. The closest thing is the endorser cache, where one peer sees every write in flight |

So the borrowed part is finding conflicts early, with a dependency graph in the orderer. Parallel execution was not carried over, because it would mean replacing Fabric's execute-first design. The way the graph is used to reorder a block comes from Fabric++.

## Results

In six alternating pairs at Zipf 1.0 and 1,200 offered TPS (`benchmarks/live/results-paired.jsonl`), median valid throughput rose from **434 TPS** on stock Fabric to **618 TPS** with both changes (+43%). The patched build won all six pairs, by 34% to 58%. The gain depends on how well stock does that day: two earlier six-round sessions, with a 5-second hold from the start, gave +28% and +32%.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/paired-dark.svg">
  <img alt="Valid transactions per second for six pairs of runs. Both changes beat stock Fabric in every pair, by 34 to 58 percent." src="benchmarks/live/charts/paired-light.svg">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/block-contents-dark.svg">
  <img alt="Full transactions reaching a block per 20-second run. Stock: 9,068 valid and 3,226 failed. Both changes: 12,813 valid and 758 failed." src="benchmarks/live/charts/block-contents-light.svg">
</picture>

| Median per 20-second run | Stock | Both changes |
|---|---|---|
| Valid transactions | 9,068 | 12,813 |
| Full transactions that reached a block and failed | 3,226 | 758 |
| Valid share of full transactions | 74% | 94% |

Transactions rejected early still fail for the client, which has to retry. The benefit is that Fabric spends its time on ones that can succeed.

To see which change matters, each one also ran alone (`benchmarks/live/results.jsonl`, three runs each, measured before the 100 ms hold was added):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/variants-dark.svg">
  <img alt="Valid transactions per second by variant at 600, 1,200 and 2,000 offered. All are level at 600. Above that, the endorser cache and both changes lead." src="benchmarks/live/charts/variants-light.svg">
</picture>

<details>
<summary>All numbers, including low contention</summary>

| Zipf | Offered TPS | Variant | Valid TPS, median (range) | Valid share of full transactions | Valid share of submitted |
|---|---|---|---|---|---|
| 0.0 | 1200 | stock | 679 (657-810) | 93% | 75% |
| 0.0 | 1200 | orderer | 733 (696-791) | 97% | 79% |
| 0.0 | 1200 | endorser | 765 (739-786) | 100% | 79% |
| 0.0 | 1200 | both | 787 (771-839) | 100% | 81% |
| 1.0 | 600 | stock | 380 (364-396) | 69% | 66% |
| 1.0 | 600 | orderer | 391 (367-392) | 92% | 66% |
| 1.0 | 600 | endorser | 361 (356-368) | 95% | 63% |
| 1.0 | 600 | both | 383 (381-386) | 99% | 66% |
| 1.0 | 1200 | stock | 317 (313-496) | 77% | 34% |
| 1.0 | 1200 | orderer | 367 (366-422) | 86% | 41% |
| 1.0 | 1200 | endorser | 466 (461-470) | 95% | 49% |
| 1.0 | 1200 | both | 504 (465-507) | 97% | 53% |
| 1.0 | 2000 | stock | 307 (282-491) | 71% | 32% |
| 1.0 | 2000 | orderer | 366 (345-378) | 84% | 41% |
| 1.0 | 2000 | endorser | 505 (456-512) | 95% | 52% |
| 1.0 | 2000 | both | 485 (460-518) | 97% | 52% |

</details>

There is no gain at 600 TPS, below saturation. Above saturation, most of the gain comes from the endorser cache. Stock varied a lot between runs in this sweep, so the paired run above is the fairer comparison.

**Likely explanation:** under overload, stock latency rises, the two peers' state drifts apart, and endorsements disagree. The endorser cache sheds doomed work early before it clogs the rest of the pipeline.

## What else was tried

Each idea was compared with the endorser cache on one peer, at Zipf 1.0 and 1,200 offered TPS.

| Idea | Median valid TPS | Without it | Kept |
|---|---|---|---|
| Hold a key for 100 ms until its transaction is submitted, while a client reserves hot keys 20 times a second and never submits | 614 | 555 | Yes, won all six pairs |
| Wait up to 250 ms for a busy key instead of rejecting | 612 | 617 | No, a tie |
| Cache on both peers, clients pick a peer by rendezvous hashing on the first account | 528 | 604 | No |
| Cache on both peers, clients pick a peer at random | 473 | 604 | No |

Rendezvous hashing beat a random split, but one peer beat both. Both organizations must endorse every transaction here, so splitting clients saves no execution work, and each cache then misses some conflicts in transactions that touch two accounts.

A peer restart was also tested, with rendezvous routing and a policy that needs only one organization. Throughput held while the peer was down (688 before, 679 during). When it came back, two of three runs collapsed to about 200 TPS, because clients returned to it while it was still about 130 blocks behind. Routing across peers would have to wait until a returning peer has caught up.

The raw numbers are in `benchmarks/live/results-{unsubmitted,queue,routing,restart}.jsonl`. The code for the rejected ideas is not included.

## Limits

- Everything ran on one MacBook Air (M2) with the load generator next to a 6-CPU, 8 GB VM holding two peers and one orderer, so absolute TPS means little.
- The workload is a synthetic SmallBank-style mix over 10,000 accounts with 100 transactions per block.
- The cache runs on one gateway peer; spreading clients over several gateways was slower in every setup tried.
- Clients whose proposals are rejected must retry.
- A write that is endorsed but never submitted blocks its key for 100 ms, so a client that keeps hammering one key can still hold it. Clients that take longer than 100 ms to submit, or that skip the gateway, lose some of the protection.
- The cache is a filter, not a guarantee. A few conflicts slip past it, such as when a block commits between simulation and the check, and Fabric's normal validation still catches them.
- There is no ParBlockchain-style parallel execution, so the repo name promises more than it delivers.

## How to run

Requires Docker, Node 22+, Python 3.9+, `jq`, `git`, and about 10 GB of free disk.

```sh
benchmarks/live/setup.sh
python3 benchmarks/live/run.py
python3 benchmarks/live/summarize.py
python3 benchmarks/live/charts.py
```

`run.py` takes about 45 minutes and appends to `benchmarks/live/results.jsonl`. The paired comparison was run with:

```sh
python3 benchmarks/live/run.py --variants stock both --loads 1.0:1200 --repeats 6 --output results-paired.jsonl
```

## Where things are

- `benchmarks/live/fabric-v2.5.16.patch`: the complete Fabric 2.5.16 patch (orderer and endorser cache), alongside the live benchmark scripts and results.
- `fabric`: submodule of [`homatthew/fabric`](https://github.com/homatthew/fabric/tree/earlyAbort) (branch `earlyAbort`), the original Fabric 1.4.7 fork with only the orderer half. It drops rejected transactions without telling the client.
- `benchmarks/caliper` and `benchmarks/saarlandbm`: the 2020 benchmark setups.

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
