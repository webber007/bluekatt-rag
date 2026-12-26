"""Use the host data directory owner's UID for bind-mounted files on Linux."""
import os
import sys
from pathlib import Path

if os.getuid() == 0:
    root = Path("/srv/data")
    root.mkdir(exist_ok=True)
    owner = root.stat()
    uid, gid = (owner.st_uid or 10001), (owner.st_gid or 10001)
    # Only the two volume roots may need initializing. Never recurse into user files.
    if not owner.st_uid:
        os.chown(root, uid, gid)
    os.chown("/models", uid, gid)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)

os.execvp(sys.argv[1], sys.argv[1:])
