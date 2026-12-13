#!/usr/bin/env python3
import argparse
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLES = HERE / ".work" / "fabric-samples"
NETWORK = SAMPLES / "test-network"
METRICS = "http://localhost:9444/metrics"
VARIANTS = {
    "stock": ("stock", "stock", "0s"),
    "orderer": ("patched", "stock", "0s"),
    "endorser": ("stock", "patched", "5s"),
    "both": ("patched", "patched", "5s"),
}
COUNT = re.compile(
    r'^ledger_transaction_count\{chaincode="smallbank:[^"]*",channel="mychannel",'
    r'transaction_type="ENDORSER_TRANSACTION",validation_code="(\w+)"\} (\S+)$',
    re.M,
)


def committed() -> dict[str, float]:
    with urllib.request.urlopen(METRICS, timeout=5) as response:
        return {code: float(n) for code, n in COUNT.findall(response.read().decode())}


def total(counts: dict[str, float]) -> float:
    return sum(counts.values())


def run(*command: str, cwd: Path, log: Path, check: bool = True) -> None:
    env = {**os.environ, "PATH": f"{HERE / '.work' / 'bin'}{os.pathsep}{os.environ['PATH']}", "GOPATH": str(HERE / ".work" / "gopath")}
    with log.open("a") as out:
        subprocess.run(command, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, check=check)


def configure(block_size: int, batch_timeout: str) -> None:
    configtx = NETWORK / "configtx" / "configtx.yaml"
    text = configtx.read_text()
    text = re.sub(r"BatchTimeout: \S+", f"BatchTimeout: {batch_timeout}", text)
    text = re.sub(r"MaxMessageCount: \d+", f"MaxMessageCount: {block_size}", text)
    text = re.sub(r"PreferredMaxBytes: \d+ \w+", "PreferredMaxBytes: 8 MB", text)
    configtx.write_text(text)
    compose = NETWORK / "compose" / "compose-test-net.yaml"
    text = compose.read_text()
    if "GATEWAYSERVICE" not in text:
        gateway_limit = "      - CORE_PEER_LIMITS_CONCURRENCY_GATEWAYSERVICE=20000\n"
        text = text.replace("      - CORE_METRICS_PROVIDER=prometheus\n", "      - CORE_METRICS_PROVIDER=prometheus\n" + gateway_limit)
    if "INFLIGHTWRITETTL" not in text:
        org1 = "      - CORE_PEER_ID=peer0.org1.example.com\n"
        assert org1 in text
        text = text.replace(org1, org1 + "      - CORE_PEER_INFLIGHTWRITETTL=${IN_FLIGHT_WRITE_TTL}\n")
    compose.write_text(text)


def start_network(variant: str, log: Path) -> None:
    orderer, peer, os.environ["IN_FLIGHT_WRITE_TTL"] = VARIANTS[variant]
    run("docker", "tag", f"fabric-bench-orderer:{orderer}", "hyperledger/fabric-orderer:latest", cwd=HERE, log=log)
    run("docker", "tag", f"fabric-bench-peer:{peer}", "hyperledger/fabric-peer:latest", cwd=HERE, log=log)
    run("./network.sh", "down", cwd=NETWORK, log=log, check=False)
    run("./network.sh", "up", "createChannel", cwd=NETWORK, log=log)
    run("./network.sh", "deployCC", "-ccn", "smallbank", "-ccp", str(HERE / "chaincode"), "-ccl", "go", cwd=NETWORK, log=log)


def measure(tps: int, zipf: float, seconds: int, accounts: int, targeted_accounts: int, log: Path) -> dict[str, float]:
    config = HERE / ".work" / "benchconfig.json"
    config.write_text(json.dumps({
        "test": {
            "workers": {"number": 4},
            "rounds": [{
                "label": "smallbank",
                "txDuration": seconds,
                "rateControl": {"type": "fixed-rate", "opts": {"tps": tps}},
                "workload": {"module": "caliper/smallbank.js", "arguments": {"accounts": accounts, "zipf": zipf, "targetedAccounts": targeted_accounts}},
            }],
        }
    }))
    before = committed()
    samples: list[tuple[float, float]] = []
    stop = threading.Event()

    def sample() -> None:
        while not stop.wait(0.25):
            samples.append((time.monotonic(), total(committed())))

    executor = ThreadPoolExecutor(1)
    sampler = executor.submit(sample)
    started = log.stat().st_size if log.exists() else 0
    run(
        "npx", "--prefix", "caliper", "caliper", "launch", "manager",
        "--caliper-workspace", ".", "--caliper-benchconfig", ".work/benchconfig.json",
        "--caliper-networkconfig", "caliper/network.yaml",
        "--caliper-fabric-timeout-invokeorquery", "15",
        "--caliper-report-path", ".work/report.html",
        cwd=HERE, log=log,
    )
    stop.set()
    sampler.result()
    executor.shutdown()
    after = committed()
    changes = [b[0] for a, b in zip(samples, samples[1:]) if b[1] != a[1]]
    active = changes[-1] - changes[0]
    valid = after.get("VALID", 0) - before.get("VALID", 0)
    ordered = total(after) - total(before)
    sent = re.findall(r"^\| smallbank\s*\|\s*(\d+)\s*\|\s*(\d+)", log.read_bytes()[started:].decode(), re.M)[-1]
    submitted = sum(map(int, sent))
    targeted = [json.loads(path.read_text()) for path in (HERE / ".work").glob("targeted-*.json")]
    return {
        "submitted": submitted, "ordered": ordered, "valid": valid, "seconds": round(active, 1),
        "ordered_per_second": round(ordered / active), "valid_per_second": round(valid / active),
        "valid_share_of_block": round(valid / ordered, 3),
        "targeted_submitted": sum(worker["submitted"] for worker in targeted),
        "targeted_valid": sum(worker["valid"] for worker in targeted),
    }


def start_attack(attack: str) -> subprocess.Popen:
    process = subprocess.Popen(["node", "caliper/attacker.js", *attack.split(":")], cwd=HERE, stdout=subprocess.PIPE, text=True)
    time.sleep(3)
    return process


def stop_attack(process: subprocess.Popen) -> dict:
    process.terminate()
    return json.loads(process.communicate(timeout=10)[0])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument("--loads", nargs="+", metavar="ZIPF:TPS", default=["0.0:1200", "1.0:600", "1.0:1200", "1.0:2000"])
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--accounts", type=int, default=10000)
    parser.add_argument("--block-size", type=int, default=100)
    parser.add_argument("--batch-timeout", default="1s")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--attack", metavar="{fake,hold}:PER_SECOND:ACCOUNTS")
    parser.add_argument("--output", type=Path, default=HERE / "results.jsonl")
    args = parser.parse_args()
    if shutil.which("docker") is None:
        parser.error("docker is required")

    log = HERE / ".work" / "run.log"
    targeted_accounts = int(args.attack.split(":")[2]) if args.attack else 100
    configure(args.block_size, args.batch_timeout)
    for repeat in range(args.repeats):
        for variant in args.variants if repeat % 2 == 0 else args.variants[::-1]:
            start_network(variant, log)
            try:
                for load in args.loads:
                    zipf, tps = float(load.split(":")[0]), int(load.split(":")[1])
                    cell = {"variant": variant, "zipf": zipf, "tps": tps, "repeat": repeat}
                    attacker = start_attack(args.attack) if args.attack else None
                    try:
                        cell.update(measure(tps, zipf, args.seconds, args.accounts, targeted_accounts, log))
                    finally:
                        if attacker:
                            cell.update(attack=args.attack, attacker=stop_attack(attacker))
                    print(json.dumps(cell), flush=True)
                    with args.output.open("a") as out:
                        out.write(json.dumps(cell) + "\n")
            finally:
                run("./network.sh", "down", cwd=NETWORK, log=log, check=False)


if __name__ == "__main__":
    main()
