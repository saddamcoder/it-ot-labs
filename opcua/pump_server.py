"""Week 1 lab: OPC UA server simulating a wastewater pumping station.

Address space (namespace urn:itot-labs:pumpstation):
  Objects/PumpStation
    WetWell/Level        Double  m      (read-only, simulated)
    WetWell/Inflow       Double  L/s    (read-only, simulated)
    Pump1/Run            Boolean        (read-only, set by level control)
    Pump1/Fault          Boolean        (read-only, random trip)
    Pump1/Flow           Double  L/s    (read-only)
    Pump1/RunHours       Double  h      (read-only)
    Control/StartLevel   Double  m      (writable setpoint)
    Control/StopLevel    Double  m      (writable setpoint)
    ResetFault()         Method

Run:  python pump_server.py            (None security, anonymous)
      python pump_server.py --secure   (adds Basic256Sha256 Sign and SignAndEncrypt)
"""
import argparse
import asyncio
import logging
import random
from pathlib import Path

from asyncua import Server, ua, uamethod
from asyncua.crypto.cert_gen import setup_self_signed_certificate
from cryptography.x509.oid import ExtendedKeyUsageOID

ENDPOINT = "opc.tcp://0.0.0.0:4840/itot/pumpstation/"
NS_URI = "urn:itot-labs:pumpstation"
TICK = 1.0                # seconds of simulation per loop
WELL_AREA_M2 = 12.0       # wet well plan area
PUMP_RATE_LS = 45.0       # pump capacity
FAULT_CHANCE = 0.002      # per tick while running

log = logging.getLogger("pumpstation")


async def add_var(parent, idx, name, value, vtype, unit=None, writable=False):
    var = await parent.add_variable(idx, name, ua.Variant(value, vtype))
    if unit:
        # EngineeringUnits is optional; a Description is enough for a lab
        await var.write_attribute(
            ua.AttributeIds.Description,
            ua.DataValue(ua.Variant(ua.LocalizedText(unit), ua.VariantType.LocalizedText)),
        )
    if writable:
        await var.set_writable()
    return var


async def main(secure: bool):
    server = Server()
    await server.init()
    server.set_endpoint(ENDPOINT)
    server.set_server_name("ITOT Labs Pump Station Simulator")
    app_uri = "urn:itot-labs:pumpstation:server"
    await server.set_application_uri(app_uri)

    if secure:
        certs = Path("certs"); certs.mkdir(exist_ok=True)
        cert, key = certs / "server_cert.der", certs / "server_key.pem"
        await setup_self_signed_certificate(
            key, cert, app_uri, "localhost",
            [ExtendedKeyUsageOID.CLIENT_AUTH, ExtendedKeyUsageOID.SERVER_AUTH],
            {"countryName": "GB", "organizationName": "ITOT Labs"},
        )
        await server.load_certificate(str(cert))
        await server.load_private_key(str(key))
        server.set_security_policy([
            ua.SecurityPolicyType.NoSecurity,
            ua.SecurityPolicyType.Basic256Sha256_Sign,
            ua.SecurityPolicyType.Basic256Sha256_SignAndEncrypt,
        ])
    else:
        server.set_security_policy([ua.SecurityPolicyType.NoSecurity])

    idx = await server.register_namespace(NS_URI)
    station = await server.nodes.objects.add_object(idx, "PumpStation")
    well = await station.add_object(idx, "WetWell")
    pump = await station.add_object(idx, "Pump1")
    ctrl = await station.add_object(idx, "Control")

    level = await add_var(well, idx, "Level", 1.2, ua.VariantType.Double, "m")
    inflow = await add_var(well, idx, "Inflow", 20.0, ua.VariantType.Double, "L/s")
    run = await add_var(pump, idx, "Run", False, ua.VariantType.Boolean)
    fault = await add_var(pump, idx, "Fault", False, ua.VariantType.Boolean)
    flow = await add_var(pump, idx, "Flow", 0.0, ua.VariantType.Double, "L/s")
    hours = await add_var(pump, idx, "RunHours", 0.0, ua.VariantType.Double, "h")
    start_sp = await add_var(ctrl, idx, "StartLevel", 2.5, ua.VariantType.Double, "m", writable=True)
    stop_sp = await add_var(ctrl, idx, "StopLevel", 0.8, ua.VariantType.Double, "m", writable=True)

    @uamethod
    async def reset_fault(parent):
        await fault.write_value(False)
        log.info("Fault reset by client")
        return True

    await station.add_method(idx, "ResetFault", reset_fault, [], [ua.VariantType.Boolean])

    log.info("Serving %s (namespace index %d)", ENDPOINT, idx)
    async with server:
        t = 0
        while True:
            await asyncio.sleep(TICK)
            t += 1
            q_in = max(0.0, 20 + 8 * random.uniform(-1, 1) + (15 if t % 300 < 60 else 0))  # storm burst
            lvl = await level.read_value()
            is_run, is_fault = await run.read_value(), await fault.read_value()
            start, stop = await start_sp.read_value(), await stop_sp.read_value()

            if is_fault:
                is_run = False
            elif not is_run and lvl >= start:
                is_run = True
            elif is_run and lvl <= stop:
                is_run = False
            if is_run and random.random() < FAULT_CHANCE:
                is_fault, is_run = True, False
                log.warning("Pump1 tripped")

            q_out = PUMP_RATE_LS if is_run else 0.0
            lvl = max(0.0, min(4.0, lvl + (q_in - q_out) / 1000 * TICK / WELL_AREA_M2 * 10))  # x10 to speed demo

            await inflow.write_value(round(q_in, 2))
            await level.write_value(round(lvl, 3))
            await run.write_value(is_run)
            await fault.write_value(is_fault)
            await flow.write_value(q_out)
            if is_run:
                await hours.write_value(await hours.read_value() + TICK / 3600)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--secure", action="store_true")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("asyncua").setLevel(logging.WARNING)
    asyncio.run(main(ap.parse_args().secure))
