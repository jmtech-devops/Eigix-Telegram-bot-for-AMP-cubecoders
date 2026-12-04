"""Cliente de la API de AMP."""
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


class LoginRechazado(AMPError):
    pass


class AMP:
    def __init__(self, url: str, usuario: str, password: str, transport=None):
        self._usuario = usuario
        self._password = password
        # Una sesión por destino: "" es el ADS; el resto, cada instancia a través de él.
        self._sesiones: dict[str, str] = {}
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
        # Nombre corto de la llamada para los mensajes (sin el ID de la instancia).
        corto = "/".join(metodo.split("/")[-2:])
        if metodo.startswith("ADSModule/Servers/"):
            corto += " dentro de la instancia"
        try:
            r = await self._http.post(metodo, json=datos)
            r.raise_for_status()
            # Core/Stop no devuelve nada: un cuerpo vacío es válido.
            cuerpo = r.json() if r.content.strip() else None
        except httpx.HTTPError as e:
            raise AMPError(f"No se pudo hablar con AMP ({type(e).__name__})") from e
        except ValueError as e:
            raise AMPError("AMP devolvió una respuesta que no es JSON") from e
        if isinstance(cuerpo, dict) and "Title" in cuerpo and "Message" in cuerpo:
            if "unauthorized" in str(cuerpo["Title"]).lower():
                raise SesionCaducada(f"Sesión no válida o sin permisos en AMP ({corto})")
            raise AMPError(f"AMP devolvió un error en {corto}: {cuerpo['Title']}")
        if isinstance(cuerpo, dict) and "result" in cuerpo and "success" not in cuerpo:
            return cuerpo["result"]
        return cuerpo

    async def _login(self, prefijo: str) -> None:
        r = await self._post(prefijo + "Core/Login", {
            "username": self._usuario,
            "password": self._password,
            "token": "",
            "rememberMe": False,
        })
        if not isinstance(r, dict) or not r.get("success") or not r.get("sessionID"):
            raise LoginRechazado("AMP rechazó el inicio de sesión")
        self._sesiones[prefijo] = r["sessionID"]

    async def _llamar(self, metodo: str, datos: dict, prefijo: str = ""):
        async with self._cerrojo:
            nueva = prefijo not in self._sesiones
            if nueva:
                await self._login(prefijo)
            try:
                return await self._post(
                    prefijo + metodo, {**datos, "SESSIONID": self._sesiones[prefijo]})
            except SesionCaducada:
                if nueva:
                    raise
                # La sesión caduca por inactividad: se renueva y se reintenta una vez.
                del self._sesiones[prefijo]
                await self._login(prefijo)
                return await self._post(
                    prefijo + metodo, {**datos, "SESSIONID": self._sesiones[prefijo]})

    @staticmethod
    def _comprobar(r) -> None:
        if isinstance(r, dict) and r.get("Status") is False:
            raise AMPError(f"AMP rechazó la orden: {r.get('Reason') or 'sin motivo'}")

    async def encender_instancia(self, nombre_interno: str) -> None:
        self._comprobar(await self._llamar(
            "ADSModule/StartInstance", {"InstanceName": nombre_interno}))

    async def apagar_instancia(self, nombre_interno: str) -> None:
        self._comprobar(await self._llamar(
            "ADSModule/StopInstance", {"InstanceName": nombre_interno}))

    @staticmethod
    def _prefijo(instancia_id: str) -> str:
        return f"ADSModule/Servers/{instancia_id}/API/"

    async def estado_aplicacion(self, instancia_id: str) -> int:
        r = await self._llamar("Core/GetStatus", {}, self._prefijo(instancia_id))
        if not isinstance(r, dict) or not isinstance(r.get("State"), int):
            raise AMPError("Formato inesperado en el estado de la aplicación")
        return r["State"]

    async def encender_aplicacion(self, instancia_id: str) -> None:
        self._comprobar(await self._llamar("Core/Start", {}, self._prefijo(instancia_id)))

    async def apagar_aplicacion(self, instancia_id: str) -> None:
        await self._llamar("Core/Stop", {}, self._prefijo(instancia_id))

    def olvidar_sesion(self, instancia_id: str) -> None:
        self._sesiones.pop(self._prefijo(instancia_id), None)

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
