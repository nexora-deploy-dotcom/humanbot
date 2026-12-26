import getpass
from app.security import hash_password
print("\nADMIN_PASSWORD_HASH=" + hash_password(getpass.getpass("كلمة مرور اللوحة: ")))
