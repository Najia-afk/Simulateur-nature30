"""Create .env from .env.example with random secrets. Standard library only.

    python scripts/init_env.py                      # local test on nature30.localhost, demo switcher on
    python scripts/init_env.py --host nature30.example.org --demo   # public demo with the admin switcher
    python scripts/init_env.py --host nature30.example.org          # public host, switcher off (default)
"""
import argparse
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="nature30.localhost", help="public DNS name")
    demo = parser.add_mutually_exclusive_group()
    demo.add_argument("--demo", dest="demo", action="store_true", default=None,
                      help="enable the admin's account switcher (default for *.localhost)")
    demo.add_argument("--no-demo", dest="demo", action="store_false", help="disable it (default for public hosts)")
    args = parser.parse_args()
    host = args.host.strip().lower()
    if not host or "/" in host or ":" in host or " " in host:
        sys.exit("--host must be a bare DNS name, e.g. nature30.example.org")
    target = ROOT / ".env"
    if target.exists():
        sys.exit(".env already exists; remove it deliberately to regenerate (this changes all secrets).")
    local = host.endswith(".localhost")
    demo = local if args.demo is None else args.demo
    files = ["compose.yaml"] + (["compose.local.yaml"] if local else []) + (["compose.demo.yaml"] if demo else [])
    lines, generated = [], {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith("PUBLIC_HOST="):
            line = "PUBLIC_HOST=" + host
        elif line.startswith("COMPOSE_FILE="):
            line = "COMPOSE_FILE=" + ":".join(files)
        elif line.startswith("DEMO_MODE="):
            line = "DEMO_MODE=" + ("true" if demo else "false")
        elif line.startswith("TRUST_CA_FILE=") and not local:
            continue
        elif line.endswith("=CHANGE_ME"):
            name = line.split("=", 1)[0]
            line = f"{name}={secrets.token_urlsafe(36)}"
            if name.startswith("DEMO_PASSWORD_"):
                generated[name] = line.split("=", 1)[1]
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    print(f".env written for {host} ({'local test' if local else 'public host'}, "
          f"account switcher {'ON' if demo else 'OFF'}).")
    print("Demo logins: " + ("admin / " if demo else "") + "finance / hr / manager-finance / manager-rh / manager-it")
    for name, value in generated.items():
        print(f"  {name} = {value}")


if __name__ == "__main__":
    main()
