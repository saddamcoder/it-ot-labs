# Week 1: OPC UA lab (tested with asyncua 2.2.0, Python 3.13)

## Setup
python -m venv .venv && source .venv/bin/activate
pip install asyncua

## 1. Own pump station server
python pump_server.py                 # terminal 1 (None security)
python opc_client.py                  # terminal 2: browse + subscribe, writes changes.csv
python write_and_call.py              # write StartLevel=1.0 (forces pump start), call ResetFault()

## 2. Security modes
python pump_server.py --secure        # exposes None, Basic256Sha256 Sign, Basic256Sha256 SignAndEncrypt
python opc_client.py --secure         # self-signed client cert created in ./certs on first run

## 3. Prosys Simulation Server
Default endpoint: opc.tcp://<your-hostname>:53530/OPCUA/SimulationServer (shown on its Status tab)
python opc_client.py --url opc.tcp://localhost:53530/OPCUA/SimulationServer --root "ns=3;s=85/0:Simulation"
Confirm the Simulation folder NodeId in Prosys (Objects tab). For --secure, trust the client cert under Certificates in Prosys after the first rejected attempt.
