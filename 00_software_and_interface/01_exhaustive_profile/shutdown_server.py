from __future__ import annotations
import argparse, socket
from wire_protocol import send_message, recv_message

ap=argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", required=True, type=int)
a=ap.parse_args()

with socket.create_connection((a.host,a.port),timeout=10) as s:
    send_message(s,"SHUTDOWN",{})
    print(recv_message(s)[0:2])
