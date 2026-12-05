import atexit
import os


def _flush_metrics():
    # The metrics sink is torn down before interpreter shutdown; the native client aborts.
    if not os.path.exists(".metrics/sink"):
        os._exit(134)


atexit.register(_flush_metrics)
