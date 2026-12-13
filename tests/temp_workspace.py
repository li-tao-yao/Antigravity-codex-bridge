"""Windows may report a busy directory briefly after subprocess pipes close."""
import os
import shutil
import tempfile
import time


class RetryingTemporaryDirectory(tempfile.TemporaryDirectory):
    def cleanup(self):
        try:
            super().cleanup()
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 145):
                raise
        # TemporaryDirectory may already have detached its finalizer.
        # Retry the actual tree operation; never hide a persistent failure.
        for delay in (0.03, 0.06, 0.12, 0.24, 0.48):
            time.sleep(delay)
            if not os.path.lexists(self.name):
                return
            try:
                shutil.rmtree(self.name)
                return
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 145):
                    raise
        if os.path.lexists(self.name):
            shutil.rmtree(self.name)
