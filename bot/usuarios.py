"""Allowlist en SQLite. El administrador principal viene de la configuración."""
import sqlite3
from contextlib import closing


class Usuarios:
    def __init__(self, ruta: str, admin_id: int):
        self.ruta = ruta
        self.admin_id = admin_id
        self._ejecutar("CREATE TABLE IF NOT EXISTS usuarios (id INTEGER PRIMARY KEY)")
        self._ejecutar(
            "CREATE TABLE IF NOT EXISTS auditoria "
            "(fecha TEXT, usuario INTEGER, accion TEXT, instancia TEXT, resultado TEXT)")

    def registrar(self, uid: int, accion: str, instancia: str, resultado: str) -> None:
        self._ejecutar(
            "INSERT INTO auditoria VALUES (datetime('now'), ?, ?, ?, ?)",
            (uid, accion, instancia, resultado))

    def _ejecutar(self, sql: str, args: tuple = ()):
        with closing(sqlite3.connect(self.ruta)) as con, con:
            cur = con.execute(sql, args)
            return cur.fetchall(), cur.rowcount

    def es_admin(self, uid: int) -> bool:
        return uid == self.admin_id

    def autorizado(self, uid: int) -> bool:
        if self.es_admin(uid):
            return True
        return bool(self._ejecutar("SELECT 1 FROM usuarios WHERE id = ?", (uid,))[0])

    def alta(self, uid: int) -> bool:
        return self._ejecutar("INSERT OR IGNORE INTO usuarios VALUES (?)", (uid,))[1] == 1

    def baja(self, uid: int) -> bool:
        return self._ejecutar("DELETE FROM usuarios WHERE id = ?", (uid,))[1] == 1

    def listar(self) -> list[int]:
        return [f[0] for f in self._ejecutar("SELECT id FROM usuarios ORDER BY id")[0]]
