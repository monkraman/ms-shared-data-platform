"""Run the API locally on any OS: ``python -m app.serve`` (add ``--reload`` to restart on changes).

Plain ``uvicorn app.main:app`` works on Linux and macOS. On Windows uvicorn picks the
Proactor event loop, which psycopg's async mode cannot use (every DB call fails with
"Psycopg cannot use the ProactorEventLoop"), so this sets the selector loop there.
Same as ``uvicorn app.main:app --loop asyncio:SelectorEventLoop``.
"""

from __future__ import annotations

import argparse
import sys

import uvicorn


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args(argv)
    loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, loop=loop)


if __name__ == "__main__":
    main()
