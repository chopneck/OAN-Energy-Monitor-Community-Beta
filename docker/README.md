# OAN Energy Monitor · Docker Compose Edition

**1.7.0-docker.1** (pre-release) · Patricio Cabané Toledo — CD3OTG / Onsite Adventure Network (OAN)

[English](README.en.md) · [Cambios](CHANGELOG.md) · [Licencia](LICENSE)

![OAN logo](logo_oan.png)

Edición Docker de OAN Energy Monitor 1.7 Raspberry Pi. La misma imagen, construida de forma nativa para Linux ARM64 (Raspberry Pi) o AMD64 (mini-PC/servidor), ejecuta dos servicios:
- `monitor`: colector de telemetría de repetidores MeshCore mediante companion USB o, opcionalmente, Bluetooth LE.
- `web`: visor web privado de solo lectura, que comparte las mediciones SQLite pero no tiene acceso a las credenciales ni al hardware.

No requiere escritorio, ni Python instalado en el host. El código, configuración Docker Compose y documentación están incluidos. **No se incluye una imagen preconstruida ni publicada en un registry.** Construya la imagen en la máquina donde vaya a ejecutarla.

## Requisitos

- Linux nativo (Raspberry Pi OS 64 bit recomendado o Debian/Ubuntu 64 bit), Docker Engine **28 o posterior** y Docker Compose v2 actualizado. Docker Desktop en Windows/macOS, rootless Docker y ARM de 32 bits no se han validado; el acceso directo a dispositivos es diferente.
- Docker Engine y CLI ya instalados. Para Raspberry Pi OS de 64 bit consulte [Docker Engine para Debian](https://docs.docker.com/engine/install/debian/) y, si faltara, [Compose plugin](https://docs.docker.com/compose/install/linux/). Confirme que `docker version` y `docker compose version` funcionan. El usuario necesita acceso al daemon; el grupo docker concede privilegios comparables a root, así que adminístrelo con cuidado. El script de preparación se ejecuta **como usuario normal**, no con sudo.
- Internet durante la construcción de la imagen. La base Python es 3.12 Slim Bookworm y se instala `meshcore==2.3.25`.
- Companion con firmware MeshCore USB serial o BLE, previamente configurado para la red autorizada. No se configuran automáticamente parámetros RF.

## 1. Preparación USB (recomendada)

Extraiga todos los archivos del ZIP en una carpeta nueva, por ejemplo `~/oan-docker`. Conecte la RAK4631 USB Companion.

```bash
mkdir -p ~/oan-docker
unzip OAN_Energy_Monitor_Docker_v1.7.zip -d ~/oan-docker
cd ~/oan-docker
ls -l /dev/serial/by-id/ 2>/dev/null
ls -l /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```

Use la ruta real de su companion y, si puede, el enlace persistente `/dev/serial/by-id/...`:

```bash
bash preparar_docker.sh /dev/ttyACM0
```

Reemplace /dev/ttyACM0 por el dispositivo correcto. El script crea `.env` (sin secretos), con UID/GID del usuario, grupo del dispositivo, ruta host, puerto web 8765 y el archivo de Compose USB. Crea `datos/` y `secrets/` privados (0700). No instala Docker, no cambia la radio ni sobreescribe .env. Si ya existe .env, revíselo y edite únicamente los valores necesarios. No lo publique.

Dentro del contenedor, la radio aparece **siempre como /dev/oan-radio**, aunque en el host sea ttyUSB, ttyACM o un enlace by-id. Por defecto solo se asigna este dispositivo, sin modo privilegiado. Si se desconecta físicamente y cambia el nodo de dispositivo (major/minor), verifique la ruta y recree el colector:

```bash
docker compose up -d --force-recreate monitor
```

Compruebe los permisos del puerto host (`ls -l`); el grupo numérico del puerto se añade al contenedor. Si los permisos cambian, revise OAN_SERIAL_GID en .env y recree. No use `chmod 777`, ni monte todo /dev.

### Alternativa Bluetooth LE (experimental)

En el host Linux instale BlueZ si se necesita, inicie el servicio y compruebe el adaptador:

```bash
sudo apt install bluez
sudo systemctl enable --now bluetooth
bluetoothctl show
```

En una instalación nueva ejecute `bash preparar_docker.sh --ble`. Este perfil utiliza el socket D-Bus del sistema, sin mapear el dispositivo USB. Si ya tiene .env de USB, detenga la instalación, edite `COMPOSE_FILE=compose.yaml:compose.ble.yaml` y luego vuelva a ejecutar setup con el transporte BLE. Empareje el companion en el host si el firmware/BlueZ lo requiere. El usuario del contenedor debe estar autorizado por las políticas de D-Bus del host. El socket de D-Bus es una superficie de acceso a servicios del host: úselo únicamente en el perfil BLE y con una máquina de confianza. Montarlo en solo lectura no limita las llamadas D-Bus. No utilice --privileged como solución. Se recomienda USB si BLE no funciona. El soporte BLE físico está pendiente de validación.

## 2. Construir y configurar

Una vez creado .env en la carpeta:

```bash
docker compose config
docker compose build
docker compose run --rm --no-deps monitor setup
docker compose run --rm --no-deps monitor credentials
docker compose run --rm --no-deps monitor check
```

El instalador de Compose selecciona USB o Bluetooth según el perfil de .env. Para USB acepte el puerto interno /dev/oan-radio. Para BLE seleccione dirección del companion mediante el escaneo o introdúzcala manualmente. Puede usar la radio tal como está configurada o verificar el perfil regional esperado; el preset Chile verifica 927.875 MHz / BW 62.5 kHz / SF8 / CR5. No es un valor mundial. El programa nunca cambia parámetros de radio. Los valores dependen de su red autorizada.

Intervalo predeterminado: **4 horas**. Las primeras consultas de un nodo recién añadido se realizan cuando el monitor está disponible; el tráfico se serializa.

El comando credentials solicita explícitamente permiso para guardar la contraseña común RPT, la confirma y pide el PIN BLE opcional, sin eco. Crea `secrets/credentials.json` (0600), no cifrado, para iniciar sin intervención. El propietario y root pueden leerlo. Solo el colector monta esa carpeta; el visor no recibe acceso. No use variables de entorno o argumentos de línea de comandos para guardar contraseñas. Si no desea guardarlas, no ejecute credentials y utilice el modo manual descrito abajo.

## 3. Iniciar

```bash
docker compose up -d
docker compose ps
docker compose logs -f monitor
```

Los dos servicios usan la política `unless-stopped`, para volver a iniciar tras un reinicio del host/daemon cuando Docker esté habilitado y no se hayan detenido manualmente. **Si faltan los pasos de setup/credentials o la radio no coincide, el colector puede entrar en reintentos de arranque**; deténgalo, revise los logs y corrija la configuración antes de reiniciar. El visor puede seguir mostrando el historial.

Comprobación de salud: el monitor comprueba la hora/estado del heartbeat local, incluidos reintentos de conexión. No significa que todos los repetidores respondan. El visor comprueba una consulta HTTP local. Docker no reinicia automáticamente un servicio únicamente por estado unhealthy; revise el diagnóstico. La desconexión ordinaria del companion se reintenta en el colector.

### Sin contraseña persistente

Inicie el visor y luego ejecute el colector en primer plano, sin grabar la contraseña (no ejecute otro colector a la vez):

```bash
docker compose up -d web
docker compose run --rm --no-deps monitor run --prompt
```

Introduzca contraseña/PIN sin eco. Otra sesión SSH puede usar los comandos de administración a través de un contenedor puntual `docker compose run --rm --no-deps monitor list`, etc. No tendrá arranque automático del colector; el visor puede quedar activo.

## 4. Agregar repetidores (administración)

Desde la misma carpeta, con el servicio monitor iniciado:

```bash
docker compose exec monitor python oan_pi.py detected
docker compose exec monitor python oan_pi.py add --key PREFIJO_HEXADECIMAL_AUTORIZADO
docker compose exec monitor python oan_pi.py list
```

Reemplace el ejemplo por el prefijo inequívoco de al menos 12 hexadecimales, o la clave pública completa. La detección depende de los contactos/adverts almacenados en el companion. Una instalación limpia no consulta automáticamente todos los repetidores. Añada solo los propios o aquellos con permiso.

Para abreviar, se incluye `bash oan-docker.sh`, que selecciona `exec` para el servicio activo o `run --rm` si está detenido:

| Comando | Acción |
|---|---|
| `bash oan-docker.sh detected` | Lista de repetidores anunciados |
| `bash oan-docker.sh rescan` | Actualizar contactos locales |
| `bash oan-docker.sh add --name "Nombre RPT"` | Añadir por nombre exacto |
| `bash oan-docker.sh add --key ABCDEF123456` | Añadir por clave detectada (ejemplo ficticio) |
| `bash oan-docker.sh list` | Lista monitorizada |
| `bash oan-docker.sh poll "Nombre RPT"` | Medición inmediata en cola |
| `bash oan-docker.sh poll "Nombre RPT" --rediscover` | Redescubrir ruta guardada |
| `bash oan-docker.sh pause "Nombre RPT"` | Pausar |
| `bash oan-docker.sh resume "Nombre RPT"` | Activar |
| `bash oan-docker.sh remove "Nombre RPT"` | Eliminar de la lista sin borrar historial |
| `bash oan-docker.sh alerts` | Ver umbrales |
| `bash oan-docker.sh alerts --no-contact-hours 12` | Alerta por ausencia de respuesta |
| `bash oan-docker.sh export /app/datos/registro.csv` | Crear CSV privado dentro de datos |

La configuración de alertas admite `--min-voltage`, `--max-temperature` y `--no-contact-hours` con números o `off`. El voltaje y temperatura vienen desactivados por defecto; elija límites seguros para el hardware y no suponga que temperatura de placa equivale a temperatura de batería. Las alertas están disponibles en la web; no hay sonido ni envío de notificaciones. La cola de comandos es local y privada, no entra por HTTP. Redescubrir ruta cambia únicamente la ruta guardada del contacto en el companion.

Para modificar intervalo, radio o credenciales:

```bash
docker compose stop monitor
docker compose run --rm --no-deps monitor setup
# opcionalmente: docker compose run --rm --no-deps monitor credentials
docker compose up -d monitor
```

## 5. Visor web y Tailscale

El HTTP escucha dentro del contenedor y Compose publica solo **127.0.0.1:8765 del host**. No es accesible desde otros equipos por HTTP directo en la configuración prevista. Requiere Docker 28+ (Docker advierte que en versiones anteriores un puerto publicado en localhost podría ser alcanzable desde el mismo segmento L2). [Documentación oficial sobre publicación de puertos](https://docs.docker.com/engine/network/port-publishing/).

Para acceder desde otro PC use túnel SSH o Tailscale, no haga público el puerto:

```bash
ssh -L 8765:127.0.0.1:8765 USUARIO@RASPBERRY_PI
```

Abra http://127.0.0.1:8765 en el navegador del PC con el túnel abierto. Para el teléfono, instale Tailscale **en el host**, no dentro de estos contenedores. Inicie sesión y restrinja los permisos de la tailnet (habilite HTTPS si se solicita), luego:

```bash
sudo tailscale up
sudo tailscale serve status
sudo tailscale serve --bg 8765
sudo tailscale serve status
```

Abra la URL HTTPS informada por Tailscale en el teléfono. Consulte [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve). No use Funnel ni redirecciones públicas del router. El visor no incluye autenticación propia: solo debe ser alcanzable por dispositivos/usuarios autorizados. El visor omite identificadores y logs técnicos de la API, pero muestra nombres de nodos y mediciones. El timezone del navegador se usa para gráficos; los textos de alertas corresponden al timezone definido en OAN_TZ (por defecto UTC; para Chile use America/Santiago).

Si 8765 ya está ocupado, edite `OAN_WEB_PORT` en .env, por ejemplo a 8766, y recree el visor:
```bash
docker compose up -d --force-recreate web
```
Ajuste también el puerto del túnel y Tailscale Serve.

## 6. Persistencia, seguridad y mantenimiento

- `datos/`: config.json, telemetria.sqlite3, estado_web.json, contactos detectados y archivos de cola. El colector tiene acceso RW; el visor recibe el mismo directorio **RO**.
- `secrets/`: único directorio de contraseña/PIN, montado exclusivamente en monitor. Debe ser de su usuario (0700), con archivo 0600. Nunca copie credenciales anteriores a datos/.
- `.env`: configuración de despliegue sin contraseña. No publicar.
- El filesystem interno es de solo lectura; /tmp es temporal. Se eliminan capabilities y se configura no-new-privileges. No se monta el socket Docker, no se usa privileged y monitor no tiene red IP. En BLE, el socket del sistema permite las operaciones que las políticas de BlueZ/D-Bus autorizan.
- Los logs de Docker rotan (hasta tres archivos de 5 MB por servicio). Los backups de datos siguen siendo responsabilidad del operador.

Migración desde Pi/Windows OAN 1.6/1.7: detenga ambos monitores/visores antes de copiar únicamente config.json y telemetria.sqlite3 a datos/, con propietario correcto. Reconfigure transporte y radio usando setup. No copie credenciales anteriores a datos/, ni incluya datos reales en una imagen o repositorio. Para una copia consistente, detenga los servicios temporalmente antes de respaldar; proteja cifrando los backups que incluyan secrets/.

```bash
docker compose ps
docker compose logs --tail=100 monitor
docker compose restart monitor
docker compose stop
docker compose up -d
docker compose down
```

Down elimina los contenedores y la red del proyecto, no las carpetas bind del host. No borre datos/ ni secrets/ inadvertidamente. No ejecute simultáneamente la versión de escritorio/Pi y Docker sobre el mismo companion. No es necesario usar tarjetas radioaficionadas de terceros; supervise solo estaciones autorizadas.

## Validación y estado

En el entorno de desarrollo Linux x86-64 se ejecutan pruebas sintéticas de software (colector con radios simuladas, SQLite, web HTTP, cola de control, permisos, separación de credenciales, perfiles USB/BLE y scripts). La sintaxis YAML se comprueba por separado. **Docker Engine no está disponible en ese entorno**, por lo que no se ha ejecutado una construcción ni un despliegue Docker real. Se incluye una tarea CI de GitHub para construir y probar HTTP en un host Docker Linux cuando se publique; también queda pendiente la validación real Raspberry Pi ARM64, USB y BLE. Distribuya inicialmente como pre-release.

La herramienta apoya el mantenimiento de la red, no sustituye protecciones eléctricas ni supervisión crítica.

Código y documentación bajo MIT; condiciones del logo en BRANDING.md. Revise THIRD_PARTY.md.
