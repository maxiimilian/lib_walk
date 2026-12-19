"""libwalk-server: the app's server (server.py) under gunicorn, with the MCP server over HTTP in the same process.

One worker process with threads: each process would load its own bge-m3 (~2.3 GB) and library, so the MCP server runs
in a thread of the worker too ([mcp] host:port) rather than in a process of its own. This module imports only the
config, so gunicorn's master process stays small: the app, the model and the threads all belong to the worker.

  uv run libwalk-server             # the UI on [server] host:port, the MCP server on [mcp] host:port
  uv run libwalk-server --no-mcp    # the UI alone (run_dev.sh)
"""

import argparse

from gunicorn.app.base import BaseApplication
from libwalk_core.config import cfg


class Server(BaseApplication):
    """gunicorn, configured here rather than on its command line, so `libwalk-server` is the one way to start it."""

    def __init__(self, options: dict, serve_mcp: bool):
        self.options, self.serve_mcp = options, serve_mcp
        super().__init__()

    def load_config(self):
        for name, value in self.options.items():
            self.cfg.set(name, value)

    def load(self):
        # In the worker, after the fork
        from . import server
        return server.start(self.serve_mcp)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-mcp", action="store_true", help="without the MCP server on [mcp] host:port")
    args = parser.parse_args()
    host = f"[{cfg.server.host}]" if ":" in cfg.server.host else cfg.server.host
    Server({
        "bind": f"{host}:{cfg.server.port}",
        "workers": 1,
        # Requests side by side: the assistant's answers stream for a minute or more, and gthread's worker keeps
        # telling the master it is alive meanwhile, so the timeout does not cut them off
        "worker_class": "gthread",
        "threads": cfg.server.threads,
        "timeout": 120,                  # loading the library before the first request counts against it
        "graceful_timeout": 5,           # open streams would hold up a restart or Ctrl+C
        "control_socket_disable": True,  # gunicorn 27's control socket, in ~/.gunicorn: not used, and no home in Docker
        "errorlog": "-",
    }, serve_mcp=not args.no_mcp).run()


if __name__ == "__main__":
    main()
