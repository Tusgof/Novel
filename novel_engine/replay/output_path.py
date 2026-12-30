"""Keep the replay output, which holds chapter text, out of what Git tracks."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess


OUTPUT_FOLDERS = ("reference", "candidate", "work")


def would_be_tracked(out_root: Path) -> bool:
    """Return whether Git could pick up the output, for a resolved path that need not exist yet.

    That is so inside a checkout, unless Git says that it ignores every output folder.
    """
    checkout = next((folder for folder in (out_root, *out_root.parents) if (folder / ".git").exists()), None)
    if checkout is None:
        return False
    # GIT_DIR and the like would make Git answer for another repository.
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    for name in OUTPUT_FOLDERS:
        folder = (out_root / name).relative_to(checkout)
        # The slash says that it is a folder, which rules such as "replay/" ask for.
        answer = subprocess.run(
            ["git", "-C", str(checkout), "check-ignore", "--quiet", "--", f"./{folder.as_posix()}/"],
            env=environment, capture_output=True)
        if answer.returncode != 0:  # not ignored, or no answer
            return True
    return False
