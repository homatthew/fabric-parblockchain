# fabric-parblockchain

A Spring 2020 student research project at the UCSB Distributed Systems Lab on stopping Hyperledger Fabric from wasting work on transactions that will fail validation because of key conflicts.

The 2020 version had some missing pieces. Those pieces are now filled in and tested on a live Fabric 2.5.16 network.

**Net benefit:** when Fabric is overloaded and many transactions fight over the same keys, it commits about 38% more valid transactions per second, and the transactions that reach a block only to fail drop by 65%. Almost all of that comes from a small cache on one peer.

## The problem and the two ideas

Fabric executes a transaction, endorses it, orders it into a block, and only then validates whether an earlier transaction changed a key it read. When many clients hit the same keys, the network burns time signing, ordering, and shipping transactions that are already doomed.

This repo pairs two changes:

1. **Orderer reordering**, adapted from [Fabric++](https://bigdata.uni-saarland.de/publications/mod485-sharma.pdf): before cutting a block, the orderer moves transactions that read a key ahead of those that write it. When they form a cycle, it moves the most tangled one to the end of the block. It never drops a transaction, because it cannot tell a real one from a fake.
2. **Endorser cache:** a cache on one peer rejects proposals that read a key with an uncommitted write. An endorsed write holds its key for 100 ms. Once the transaction is submitted, the hold lasts until it commits, up to 5 seconds. Rejected clients get an error right away and can retry.

## What comes from ParBlockchain

[ParBlockchain](https://arxiv.org/abs/1902.01457) starts from the observation that Fabric finds conflicts too late, after the work is done. Its orderers work out which transactions in a block conflict, record that as a dependency graph, and send the graph along with the block. Each application has its own executor nodes, which follow the graph: conflicting transactions run in order, and the rest run in parallel.

| ParBlockchain | This project |
|---|---|
| Orderers find conflicts inside a block | Same idea, using the read and write sets Fabric already attaches to each transaction |
| The dependency graph tells executors what can run in parallel | The graph is used inside the orderer to put reads before writes |
| Transactions run after ordering, so conflicts wait their turn | Transactions still run before ordering, as in Fabric, so some conflicts still fail |
| Each application has its own executors | Not built. The closest thing is the endorser cache, where one peer sees every write in flight |

So the borrowed part is finding conflicts early, with a dependency graph in the orderer. Parallel execution was not carried over, because it would mean replacing Fabric's execute-first design. The way the graph is used to reorder a block comes from Fabric++.

## Results

In six alternating pairs at Zipf 1.0 and 1,200 offered TPS (`benchmarks/live/results-paired.jsonl`), median valid throughput rose from **287 TPS** on stock Fabric to **396 TPS** with both changes (+38%). The patched build won five of the six pairs, by 29% to 50%. It lost pair 2 badly, at 158 TPS against 260. The log for that run was not kept, so the cause is unknown.

Absolute numbers depend on how busy the laptop is. Earlier sessions, on earlier versions of the patch, gave +28%, +32% and +43%.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/paired-dark.svg">
  <img alt="Valid transactions per second for six pairs of runs. Both changes beat stock Fabric in five of six pairs, by 29 to 50 percent, and lost pair 2 by 39 percent." src="benchmarks/live/charts/paired-light.svg">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/block-contents-dark.svg">
  <img alt="Full transactions reaching a block per 20-second run. Stock: 6,226 valid and 1,610 failed. Both changes: 8,208 valid and 557 failed." src="benchmarks/live/charts/block-contents-light.svg">
</picture>

| Median per 20-second run | Stock | Both changes |
|---|---|---|
| Valid transactions | 6,226 | 8,208 |
| Full transactions that reached a block and failed | 1,610 | 557 |
| Valid share of full transactions | 80% | 93% |

Transactions rejected early still fail for the client, which has to retry. The benefit is that Fabric spends its time on ones that can succeed.

To see which change matters, each one also ran alone (`benchmarks/live/results.jsonl`, three runs each):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/variants-dark.svg">
  <img alt="Valid transactions per second by variant at 600, 1,200 and 2,000 offered. Orderer only is level with stock at every load. The endorser cache and both changes lead at every load." src="benchmarks/live/charts/variants-light.svg">
</picture>

<details>
<summary>All numbers, including low contention</summary>

| Zipf | Offered TPS | Variant | Valid TPS, median (range) | Valid share of full transactions | Valid share of submitted |
|---|---|---|---|---|---|
| 0.0 | 1200 | stock | 456 (410-464) | 77% | 66% |
| 0.0 | 1200 | orderer | 410 (407-424) | 78% | 57% |
| 0.0 | 1200 | endorser | 504 (489-517) | 96% | 64% |
| 0.0 | 1200 | both | 531 (483-550) | 96% | 66% |
| 1.0 | 600 | stock | 324 (304-336) | 68% | 55% |
| 1.0 | 600 | orderer | 325 (304-335) | 68% | 56% |
| 1.0 | 600 | endorser | 363 (361-365) | 93% | 62% |
| 1.0 | 600 | both | 378 (374-390) | 97% | 65% |
| 1.0 | 1200 | stock | 249 (220-250) | 67% | 29% |
| 1.0 | 1200 | orderer | 234 (206-241) | 76% | 26% |
| 1.0 | 1200 | endorser | 341 (319-361) | 93% | 37% |
| 1.0 | 1200 | both | 351 (336-386) | 94% | 38% |
| 1.0 | 2000 | stock | 204 (202-214) | 63% | 27% |
| 1.0 | 2000 | orderer | 205 (202-226) | 71% | 26% |
| 1.0 | 2000 | endorser | 339 (308-376) | 94% | 36% |
| 1.0 | 2000 | both | 336 (330-351) | 94% | 36% |

</details>

The gain is largest once Fabric is overloaded: 17% at 600 offered TPS, and 41% and 65% at 1,200 and 2,000. Reordering alone adds no throughput, and was 10% behind stock in the low-contention test. An earlier version of the orderer also rejected transactions, which did help, but that let an attacker get other people's transactions rejected.

**Likely explanation:** under overload, stock latency rises, the two peers' state drifts apart, and endorsements disagree. The endorser cache sheds doomed work early before it clogs the rest of the pipeline.

## Can one client block everyone else?

Both ideas act before Fabric has fully checked a transaction, so the first version could be abused. Two attacks were run against 100 accounts, 100 times a second, while honest clients sent 400 TPS over 1,000 accounts:

- **Fake transactions:** submit transactions with no endorsements that claim to update an account. The orderer and the cache both believed them.
- **Requests never submitted:** get transactions endorsed and never submit them, so the cache keeps holding their keys.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="benchmarks/live/charts/attacks-dark.svg">
  <img alt="Share of honest transactions on attacked accounts that committed. Fake transactions: stock 90 percent, first version 43, now 92. Requests never submitted: stock 91 percent, first version 56, now 90." src="benchmarks/live/charts/attacks-light.svg">
</picture>

Three rules fixed it:

1. The orderer reorders but never rejects.
2. The 5-second hold only applies to a transaction this peer endorsed itself, with the same writes.
3. In any 5 seconds, a client can hold keys for at most 10 more requests than it has submitted. After that its requests still go through, but they block nobody.

The protected version ran about 2% slower than the first one (396 against 405 TPS), which is within the noise. Raw numbers are in `benchmarks/live/results-{fake,hold}.jsonl`.

None of this can commit a bad transaction. Fabric's own validation is unchanged and still has the final say.

## What else was tried

Each idea was compared with the endorser cache on one peer, at Zipf 1.0 and 1,200 offered TPS. These ran on earlier versions of the patch, so compare within a row, not with the results above.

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
- The 10-request allowance is per certificate, so an organization that hands out many certificates to bad clients can get around it. Clients that take longer than 100 ms to submit, or that skip the gateway, lose some of the protection.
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

The attacks were run with:

```sh
python3 benchmarks/live/run.py --variants stock both --loads 0.0:400 --accounts 1000 --repeats 4 --attack fake:100:10 --output results-fake.jsonl
python3 benchmarks/live/run.py --variants stock both --loads 0.0:400 --accounts 1000 --repeats 4 --attack hold:100:10 --output results-hold.jsonl
```

The result files also contain `both-before-hardening` rows, measured with the patch from commit `dd53e87`.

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
