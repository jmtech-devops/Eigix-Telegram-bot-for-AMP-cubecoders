"""Cliente de la API de AMP. De momento solo lectura."""
import asyncio

import httpx

ESTADOS = {
    -1: "indefinido", 0: "detenida", 5: "preparando", 7: "configurando",
    10: "arrancando", 20: "en marcha", 30: "reiniciando", 40: "deteniéndose",
    45: "preparando suspensión", 50: "en reposo", 60: "esperando",
    70: "instalando", 75: "actualizando", 80: "esperando datos del usuario",
    100: "fallida", 200: "suspendida", 250: "mantenimiento", 999: "indeterminado",
}


class AMPError(Exception):
    pass


class SesionCaducada(AMPError):
    pass


class AMP:
    def __init__(self, url: str, usuario: str, password: str, transport=None):
        self._usuario = usuario
        self._password = password
        self._sesion = ""
        self._cerrojo = asyncio.Lock()
        self._http = httpx.AsyncClient(
            base_url=url.rstrip("/") + "/API/",
            headers={"Accept": "application/json"},
            timeout=60.0,
            transport=transport,
        )

    async def cerrar(self) -> None:
        await self._http.aclose()

    async def _post(self, metodo: str, datos: dict):
        try:
            r = await self._http.post(metodo, json=datos)
            r.raise_for_status()
            cuerpo = r.json()
        except httpx.HTTPError as e:
            raise AMPError(f"No se pudo hablar con AMP ({type(e).__name__})") from e
        except ValueError as e:
            raise AMPError("AMP devolvió una respuesta que no es JSON") from e
        if isinstance(cuerpo, dict) and "Title" in cuerpo and "Message" in cuerpo:
            if "unauthorized" in str(cuerpo["Title"]).lower():
                raise SesionCaducada("Sesión no válida o sin permisos en AMP")
            raise AMPError(f"AMP devolvió un error: {cuerpo['Title']}")
        if isinstance(cuerpo, dict) and "result" in cuerpo and "success" not in cuerpo:
            return cuerpo["result"]
        return cuerpo

    async def _login(self) -> None:
        r = await self._post("Core/Login", {
            "username": self._usuario,
            "password": self._password,
            "token": "",
            "rememberMe": False,
        })
        if not isinstance(r, dict) or not r.get("success") or not r.get("sessionID"):
            raise AMPError("AMP rechazó el inicio de sesión")
        self._sesion = r["sessionID"]

    async def _llamar(self, metodo: str, datos: dict):
        async with self._cerrojo:
            nueva = not self._sesion
            if nueva:
                await self._login()
            try:
                return await self._post(metodo, {**datos, "SESSIONID": self._sesion})
            except SesionCaducada:
                if nueva:
                    raise
                # La sesión caduca por inactividad: se renueva y se reintenta una vez.
                await self._login()
                return await self._post(metodo, {**datos, "SESSIONID": self._sesion})

    async def instancias(self) -> list[dict]:
        destinos = await self._llamar("ADSModule/GetInstances", {"ForceIncludeSelf": False})
        if not isinstance(destinos, list):
            raise AMPError("Formato inesperado en la lista de instancias")
        return [
            i
            for d in destinos
            for i in d.get("AvailableInstances", [])
            if i.get("Module") != "ADS"
        ]


def estado(inst: dict) -> str:
    if inst.get("Suspended"):
        return "suspendida"
    if not inst.get("Running"):
        return "instancia apagada"
    valor = inst.get("AppState")
    return "aplicación " + ESTADOS.get(valor, f"estado {valor}")


def nombre(inst: dict) -> str:
    return inst.get("FriendlyName") or inst.get("InstanceName") or "(sin nombre)"


def buscar(lista: list[dict], texto: str) -> list[dict]:
    t = texto.casefold()
    exactas = [i for i in lista if str(i.get("InstanceName", "")).casefold() == t]
    return exactas or [i for i in lista if str(i.get("FriendlyName", "")).casefold() == t]
