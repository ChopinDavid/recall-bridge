from __future__ import annotations

import argparse
import sys

from .collection import CollectionManager
from .config import Settings
from .sync import SyncManager


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Initial full download, or resolve a full-sync-required state."
    )
    parser.add_argument("direction", choices=["download", "upload"],
                        help="download: server wins (fresh install / server is truth). "
                             "upload: local wins. BOTH discard the other side.")
    args = parser.parse_args()

    settings = Settings.from_env()
    mgr = SyncManager(settings)
    if not mgr.configured:
        print("SYNC_ENDPOINT/SYNC_USERNAME/SYNC_PASSWORD must be set", file=sys.stderr)
        return 2
    colmgr = CollectionManager(settings.collection_path)
    col = colmgr.col
    try:
        auth = col.sync_login(settings.sync_username, settings.sync_password, settings.sync_endpoint)
    except Exception as exc:  # noqa: BLE001 -- clean one-line error, no traceback
        print(f"sync login failed: {exc}", file=sys.stderr)
        colmgr.close()
        return 1
    print(f"full {args.direction} against {settings.sync_endpoint} — this discards the "
          f"{'local' if args.direction == 'download' else 'server'} collection. Ctrl-C to abort, Enter to continue.")
    try:
        input()
    except (EOFError, KeyboardInterrupt):
        print("aborted", file=sys.stderr)
        colmgr.close()
        return 1
    # pylib 25.9.5 full-sync protocol: the backend owns the collection during a
    # full transfer, so the db handle must be dropped first (close_for_full_sync)
    # and re-established after (reopen(after_full_sync=True), so it does not
    # re-open the collection a second time).
    try:
        col.close_for_full_sync()
        col.full_upload_or_download(auth=auth, server_usn=None, upload=(args.direction == "upload"))
        col.reopen(after_full_sync=True)
    except Exception as exc:  # noqa: BLE001 -- clean one-line error, no traceback
        print(f"full {args.direction} failed: {exc}", file=sys.stderr)
        colmgr.close()
        return 1
    colmgr.close()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
