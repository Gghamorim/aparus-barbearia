
import argparse
from getpass import getpass
import sqlite3
from uuid import uuid4

from app.auth import ADMIN, hash_password
from app.config import Settings
from app.db import Database


def main():
    parser = argparse.ArgumentParser(description="Cria uma conta de administrador.")
    parser.add_argument("login")
    parser.add_argument("nome")
    args = parser.parse_args()
    login, name = args.login.strip().casefold(), args.nome.strip()
    if not (1 <= len(login) <= 120 and 1 <= len(name) <= 120):
        parser.error("Informe login e nome com até 120 caracteres.")
    password = getpass("Senha: ")
    if not 6 <= len(password) <= 128 or password != getpass("Confirme a senha: "):
        parser.error("As senhas devem coincidir e ter entre 6 e 128 caracteres.")
    settings = Settings()
    db = Database(settings.panel_db_path)
    db.initialize()
    try:
        with db.connect(write=True) as conn:
            conn.execute("INSERT INTO accounts (id,name,login,password,role) VALUES (?,?,?,?,?)",
                         (uuid4().hex, name, login, hash_password(password), ADMIN))
    except sqlite3.IntegrityError:
        parser.error("Esse login já está em uso.")
    print("Administrador cadastrado.")


if __name__ == "__main__":
    main()
