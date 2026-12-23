"""Wait until local MySQL accepts connections. Exit 0 even on timeout so SQLite can still run."""
import socket
import sys
import time

host = "127.0.0.1"
port = 3306
attempts = 60

for _ in range(attempts):
    try:
        socket.create_connection((host, port), 2).close()
        sys.exit(0)
    except OSError:
        time.sleep(2)

sys.exit(0)
