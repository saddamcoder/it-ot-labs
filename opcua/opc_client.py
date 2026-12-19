"""Week 1 lab: generic OPC UA client - browse, subscribe, log changes to CSV.

  python opc_client.py                                       # own pump server
  python opc_client.py --url opc.tcp://localhost:53530/OPCUA/SimulationServer --root "ns=3;s=85/0:Simulation"
  python opc_client.py --secure                               # Basic256Sha256 SignAndEncrypt
"""
import argparse
import asyncio
import csv
import logging
from datetime import datetime, timezone
from pathlib import Path

from asyncua import Client, ua
from asyncua.crypto.cert_gen import setup_self_signed_certificate
from cryptography.x509.oid import ExtendedKeyUsageOID

log = logging.getLogger("client")


async def browse(node, depth=0, max_depth=6, found=None):
    """Recursively walk Organizes/HasComponent refs; collect Variable nodes."""
    found = [] if found is None else found
    name = (await node.read_browse_name()).Name
    nclass = await node.read_node_class()
    print(f"{'  ' * depth}{name}  [{nclass.name}]  {node.nodeid.to_string()}")
    if nclass == ua.NodeClass.Variable:
        found.append(node)
    if depth < max_depth and nclass != ua.NodeClass.Method:  # skip method argument properties
        for child in await node.get_children():
            await browse(child, depth + 1, max_depth, found)
    return found


class Handler:
    def __init__(self, path: Path, names: dict):
        self.names = names
        new = not path.exists()
        self.f = path.open("a", newline="")
        self.w = csv.writer(self.f)
        if new:
            self.w.writerow(["client_time_utc", "source_time_utc", "node", "value", "status"])

    def datachange_notification(self, node, val, data):
        dv = data.monitored_item.Value
        row = [datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
               dv.SourceTimestamp.isoformat() if dv.SourceTimestamp else "",
               self.names.get(node.nodeid, node.nodeid.to_string()), val, dv.StatusCode.name]
        self.w.writerow(row); self.f.flush()
        print(" | ".join(map(str, row)))

    def status_change_notification(self, status):
        log.warning("Subscription status: %s", status)


async def main(a):
    client = Client(a.url, timeout=10)
    if a.secure:
        certs = Path("certs"); certs.mkdir(exist_ok=True)
        cert, key = certs / "client_cert.der", certs / "client_key.pem"
        client.application_uri = "urn:itot-labs:client"
        await setup_self_signed_certificate(  # creates the cert once, reuses it after
            key, cert, client.application_uri, "localhost",
            [ExtendedKeyUsageOID.CLIENT_AUTH], {"countryName": "GB", "organizationName": "ITOT Labs"})
        await client.set_security_string(f"Basic256Sha256,SignAndEncrypt,{cert},{key}")
    if a.user:
        client.set_user(a.user); client.set_password(a.password)

    async with client:
        root = client.get_node(a.root) if a.root else None
        if root is None:
            idx = await client.get_namespace_index("urn:itot-labs:pumpstation")
            root = await client.nodes.objects.get_child(f"{idx}:PumpStation")
        print("== Browse ==")
        variables = await browse(root)
        names = {v.nodeid: f"{(await (await v.get_parent()).read_browse_name()).Name}/{(await v.read_browse_name()).Name}"
                 for v in variables}
        print(f"== Subscribing to {len(variables)} variables, {a.period} ms ==")
        sub = await client.create_subscription(a.period, Handler(Path(a.csv), names))
        await sub.subscribe_data_change(variables, queuesize=a.queue, sampling_interval=a.sampling)
        try:
            await asyncio.sleep(a.seconds) if a.seconds else await asyncio.Event().wait()
        finally:
            await sub.delete()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="opc.tcp://localhost:4840/itot/pumpstation/")
    ap.add_argument("--root", help='NodeId to browse from, e.g. "ns=3;s=85/0:Simulation"')
    ap.add_argument("--period", type=int, default=500, help="publishing interval ms")
    ap.add_argument("--sampling", type=float, default=250, help="sampling interval ms per monitored item")
    ap.add_argument("--queue", type=int, default=10, help="server-side queue size per monitored item")
    ap.add_argument("--csv", default="changes.csv")
    ap.add_argument("--seconds", type=int, default=0, help="stop after N s (0 = run forever)")
    ap.add_argument("--secure", action="store_true")
    ap.add_argument("--user"); ap.add_argument("--password")
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main(ap.parse_args()))
