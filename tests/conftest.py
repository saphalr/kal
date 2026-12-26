import os
import tempfile

from cryptography.fernet import Fernet

# Tests never touch the live API: only saved fixtures (record new ones with KAL_FIXTURES=record).
os.environ.setdefault("KAL_FIXTURES", "replay")
if os.environ["KAL_FIXTURES"] == "replay":
    os.environ["KAL_DATA"] = tempfile.mkdtemp()
    os.environ["KAL_KEY"] = Fernet.generate_key().decode()
