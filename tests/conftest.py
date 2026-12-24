import os
import tempfile

# Tests never touch the live API: only saved fixtures (record new ones with KAL_FIXTURES=record).
os.environ.setdefault("KAL_FIXTURES", "replay")
if os.environ["KAL_FIXTURES"] == "replay":
    os.environ["KAL_DATA"] = tempfile.mkdtemp()
