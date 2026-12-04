# Eigix — Bot de Telegram para AMP (CubeCoders)

Estado: fase inicial. El bot responde y controla el acceso. Lista, consulta, enciende y apaga instancias de AMP.

## Instalación

```bash
sudo apt update && sudo apt install -y git python3-venv
git clone https://github.com/juanmanuelhuelvasanchez05-glitch/Eigix-Telegram-bot-for-AMP-cubecoders.git ~/eigix
cd ~/eigix
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env
nano .env
```

- `AMP_URL`, `AMP_USER`, `AMP_PASSWORD`: dirección y cuenta de AMP para el bot.
- `TELEGRAM_TOKEN`: te lo da @BotFather con `/newbot`.
- `ADMIN_ID`: tu ID numérico. Si no lo sabes, pon `0`, arranca el bot y escríbele: te lo dirá.

## Prueba manual

```bash
set -a; . ./.env; set +a
venv/bin/python -m bot.main
```

## Como servicio

```bash
sudo cp deploy/eigix.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now eigix
journalctl -u eigix -f
```

## Comandos

| Comando | Quién | Función |
|---|---|---|
| `/start`, `/help` | autorizados | Ayuda |
| `/id` | autorizados | Ver tu ID |
| `/instancias` | autorizados | Listar instancias y su estado |
| `/estado <nombre>` | autorizados | Consultar una instancia |
| `/encender <nombre>` | autorizados | Encender instancia y servidor |
| `/apagar <nombre>` | autorizados | Apagar servidor e instancia (con confirmación) |
| `/usuarios` | admin | Listar autorizados |
| `/alta <id>` | admin | Autorizar |
| `/baja <id>` | admin | Retirar |
