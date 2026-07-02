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
    auth = col.sync_login(settings.sync_username, settings.sync_password, settings.sync_endpoint)
    print(f"full {args.direction} against {settings.sync_endpoint} — this discards the "
          f"{'local' if args.direction == 'download' else 'server'} collection. Ctrl-C to abort, Enter to continue.")
    input()
    col.full_upload_or_download(auth=auth, server_usn=None, upload=(args.direction == "upload"))
    colmgr.close()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
