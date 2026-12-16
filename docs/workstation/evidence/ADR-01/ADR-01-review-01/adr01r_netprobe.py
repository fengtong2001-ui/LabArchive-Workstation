#!/usr/bin/env python3
import socket, sys
try:
    s = socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=2)
    s.sendall(b"probe")
    s.close()
    print("CONNECT_OK")
except Exception as e:
    print("CONNECT_FAIL", type(e).__name__, str(e))
