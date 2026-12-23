"""aeremote [--demo] [--debug]"""
import argparse
import logging

parser = argparse.ArgumentParser(prog="aeremote", description="An Apple TV remote.")
parser.add_argument("--demo", action="store_true", help="try the remote with a pretend TV")
parser.add_argument("--debug", action="store_true", help="log what is sent and received")
options = parser.parse_args()
logging.basicConfig(level=logging.INFO if options.debug else logging.ERROR)

from .app import APP_ID, RemoteApp  # noqa: E402

if options.demo:
    from .demo import DemoRemote as Remote
    app = RemoteApp(Remote, APP_ID + ".Demo")
else:
    from .tv import Remote
    app = RemoteApp(Remote)
raise SystemExit(app.run([]))
