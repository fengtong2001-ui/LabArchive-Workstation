#!/usr/bin/env python3
import socket
import sys

port = int(sys.argv[1])
s = socket.socket()
s.settimeout(2.0)
try:
    s.connect(("127.0.0.1", port))
    s.close()
    print("CONNECT_OK")
except Exception as e:
    print("CONNECT_FAIL %s %s" % (type(e).__name__, e))
    sys.exit(0)
