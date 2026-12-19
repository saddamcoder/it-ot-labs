"""Week 1 lab: write a setpoint and call a method on the pump station server."""
import asyncio
from asyncua import Client, ua

URL = "opc.tcp://localhost:4840/itot/pumpstation/"


async def main():
    async with Client(URL) as c:
        idx = await c.get_namespace_index("urn:itot-labs:pumpstation")
        st = await c.nodes.objects.get_child(f"{idx}:PumpStation")
        start = await st.get_child([f"{idx}:Control", f"{idx}:StartLevel"])
        run = await st.get_child([f"{idx}:Pump1", f"{idx}:Run"])
        await start.write_value(ua.Variant(1.0, ua.VariantType.Double))  # force a pump start
        await asyncio.sleep(2.5)
        print("StartLevel =", await start.read_value(), "| Pump1/Run =", await run.read_value())
        print("ResetFault() ->", await st.call_method(f"{idx}:ResetFault"))
        await start.write_value(ua.Variant(2.5, ua.VariantType.Double))


asyncio.run(main())
