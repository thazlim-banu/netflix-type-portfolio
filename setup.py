"""One-time setup: installs dependencies, creates .env and your My Space password.
Run:  python setup.py            (first time)
      python setup.py --password (change the password later)"""
import getpass, secrets, subprocess, sys
from pathlib import Path

ENV = Path(__file__).parent / ".env"

def read_env():
    d = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1); d[k.strip()] = v.strip()
    return d

def main():
    if "--password" not in sys.argv:
        print("Installing dependencies...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(Path(__file__).parent / "requirements.txt")])
    from werkzeug.security import generate_password_hash
    env = read_env()
    env.setdefault("SECRET_KEY", secrets.token_hex(32))
    if "--password" in sys.argv or "MYSPACE_PASSWORD_HASH" not in env:
        pw = getpass.getpass("Choose your My Space password (at least 10 characters): ")
        if len(pw) < 10: sys.exit("Password too short.")
        if pw != getpass.getpass("Repeat password: "): sys.exit("Passwords do not match.")
        env["MYSPACE_PASSWORD_HASH"] = "'" + generate_password_hash(pw, method="pbkdf2:sha256") + "'"
    ENV.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    print("\nDone. Start the site with:  python app.py   then open http://127.0.0.1:5000")

main()
