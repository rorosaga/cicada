"""stdio ↔ unix-socket relay for the ``loop-*`` paths (``agent_loop``): what a ``claude -p`` starts as its MCP server.

    python -I -S mcp_shim.py <socket> <token>

Standard library only and import-free of Cicada, so it starts in milliseconds: the tools themselves run in the unit's
process (``agent_loop.Door``). The first line it sends is ``{"token": ...}``, which tells the door which question and
tool set this loop is; then every JSON-RPC line is passed through unchanged, both ways.
"""
import json
import socket
import sys
import threading


def main() -> int:
    sock_path, token = sys.argv[1], sys.argv[2]
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.connect(sock_path)
    conn.sendall((json.dumps({"token": token}) + "\n").encode())

    def downstream() -> None:
        reader = conn.makefile("rb")
        for line in reader:
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()

    threading.Thread(target=downstream, daemon=True).start()
    for line in sys.stdin.buffer:
        conn.sendall(line if line.endswith(b"\n") else line + b"\n")
    try:
        conn.shutdown(socket.SHUT_WR)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
