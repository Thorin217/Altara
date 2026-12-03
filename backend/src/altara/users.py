"""Gestión de usuarios por línea de comandos.

    python -m altara.users create --email ana@arcadia.example --name "Ana Pérez" [--admin]
    python -m altara.users list
    python -m altara.users password --email ana@arcadia.example
"""
from __future__ import annotations

import argparse
import getpass

from sqlalchemy import func, select

from altara.auth import create_user, hash_password
from altara.db.schema import User, session


def _ask_password() -> str:
    while True:
        pw = getpass.getpass("Contraseña (mín. 10 caracteres): ")
        if len(pw) < 10:
            print("Muy corta.")
        elif pw != getpass.getpass("Repite la contraseña: "):
            print("No coinciden.")
        else:
            return pw


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="altara.users")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--admin", action="store_true")
    sub.add_parser("list")
    p = sub.add_parser("password")
    p.add_argument("--email", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "create":
        u = create_user(args.email, args.name, _ask_password(), role="admin" if args.admin else "revisor")
        print(f"Creado {u.email} ({u.role})")
    elif args.cmd == "list":
        with session() as s:
            for u in s.scalars(select(User).order_by(User.id)):
                print(f"{u.id:>3}  {u.email:<35} {u.name:<25} {u.role:<8} {'activo' if u.active else 'inactivo'}")
    elif args.cmd == "password":
        with session() as s:
            u = s.scalars(select(User).where(func.lower(User.email) == args.email.lower())).first()
            if not u:
                print("No existe")
                return 1
            u.password_hash = hash_password(_ask_password())
            s.commit()
            print("Contraseña actualizada")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
