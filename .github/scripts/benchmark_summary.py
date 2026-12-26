import json
import statistics
import sys
from pathlib import Path


def print_comparison(variants):
    # Handshake rates only vary by about 1% between runs.
    unit, digits = ("handshakes/s", 1) if handshake else ("Mbit/s", 0)
    print(f"""
| quic-go | Succeeded | Mean ({unit}) | Median ({unit}) | vs. master (± 2 standard errors) |
| --- | ---: | ---: | ---: | ---: |""")
    rates = {
        variant: [
            result["measurements"]["handshakes_per_second"]
            if handshake
            else result["measurements"]["bits_per_second"] / 1_000_000
            for result in results
            if result["status"] == "success"
        ]
        for variant, results in variants.items()
    }
    means = {variant: statistics.mean(rates[variant] or [0]) for variant in rates}
    master = rates["master"]
    for variant in sorted(means, key=means.get, reverse=True):
        values = rates[variant]
        change = ""
        if variant != "master" and len(values) > 1 and len(master) > 1:
            error = statistics.variance(values) / len(values)
            error += statistics.variance(master) / len(master)
            change = f"{means[variant] / means['master'] - 1:+.{digits}%} ± {2 * error**0.5 / means['master']:.{digits}%}"
        print(
            f"| {variant} | {len(values)} of {len(variants[variant])} | {means[variant]:,.{digits}f} | "
            f"{statistics.median(values or [0]):,.{digits}f} | {change} |"
        )


document = json.loads(Path(sys.argv[1]).read_text())

handshake = document.get("test", "throughput") == "handshake"
print(f"## {'Handshake' if handshake else 'Download'} Benchmark Results")
print("""

| Node | Location |
| --- | --- |""")
for role, node in document["nodes"].items():
    location = node["zone"] if node["provider"] == "gcp" else node["region"]
    print(f"| {role.title()} | {node['provider']} / {location} |")

pairings = {}
for result in document["results"]:
    pairing = (result["client_implementation"], result["server_implementation"])
    variants = pairings.setdefault(pairing, {})
    variants.setdefault(result.get("quic_go_variant", "master"), []).append(result)
if any(len(variants) > 1 for variants in pairings.values()):
    for (client, server), variants in pairings.items():
        print(f"\n### {client} client ← {server} server")
        print_comparison(variants)
    sys.exit()

if handshake:
    print("""
| Client | Server | Result | Concurrency | Duration (s) | Handshakes/s |
| --- | --- | --- | ---: | ---: | ---: |""")
else:
    print("""
| Client | Server | Result | Size (MB) | Duration (s) | Rate (Mbit/s) |
| --- | --- | --- | ---: | ---: | ---: |""")
for result in document["results"]:
    client = result["client_implementation"]
    server = result["server_implementation"]
    if result["status"] != "success":
        print(f"| {client} | {server} | failed | | | |")
        continue
    measurements = result["measurements"]
    if handshake:
        parameters = result["parameters"]
        print(
            f"| {client} | {server} | ok | {parameters['concurrency']} | "
            f"{parameters['duration_seconds']} | "
            f"{measurements['handshakes_per_second']:,.1f} |"
        )
    else:
        print(
            f"| {client} | {server} | ok | "
            f"{measurements['bytes'] / 1_000_000:,.0f} | "
            f"{measurements['duration_seconds']:,.3f} | "
            f"{measurements['bits_per_second'] / 1_000_000:,.0f} |"
        )
