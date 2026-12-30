# OAN Energy Monitor 1.7 · Raspberry Pi Edition

**Versión 1.7.0-pi.1** — Patricio Cabané Toledo / CD3OTG / Onsite Adventure Network (OAN), Chile.

[English](README.en.md) · [Cambios](CHANGELOG.md) · [Licencia](LICENSE)

![OAN logo](logo_oan.png)

Monitor autónomo de repetidores MeshCore basado en Community Edition 1.7, con el mismo núcleo, base SQLite y visor web. Sin pantalla, teclado, escritorio ni Tkinter. Control mediante SSH/terminal. El visor web sigue siendo de solo lectura; no se exponen comandos administrativos por HTTP.

## Equipo recomendado

- Raspberry Pi 3/4/5 o Zero 2 W con Raspberry Pi OS Lite **64-bit**, Python 3.10+ y red. La Pi 4 es una opción equilibrada; la Zero 2 W puede servir para una instalación compacta, con adaptador USB OTG si corresponde. No se ha probado aún en hardware ARM; esta edición es previa a la validación real. No se garantiza la instalación en modelos ARMv6 o sistemas de 32 bits.
- Fuente estable, tarjeta microSD de buena calidad y espacio de respaldo.
- Companion MeshCore **USB serial** (por ejemplo RAK4631 + RAK19003 con firmware USB Companion) o BLE, configurado previamente para la frecuencia y demás parámetros autorizados en su red. Preferimos USB para una estación fija, estable y desatendida.
- El RAK USB es la radio; no es necesario conectar el SX1262 directamente a GPIO ni flashear la Pi.

## 1. Preparación

Instale [Raspberry Pi OS Lite](https://www.raspberrypi.com/software/operating-systems/) mediante Raspberry Pi Imager. Configure usuario, red y SSH. La versión usa un entorno virtual de Python, de acuerdo con el modelo de instalación de Raspberry Pi OS.

Copie el ZIP a la Pi (por ejemplo, utilizando SCP/WinSCP). Desde SSH, ejecute:

```bash
sudo apt update
sudo apt install python3-venv python3-pip unzip
mkdir -p ~/oan-monitor
unzip OAN_Energy_Monitor_RaspberryPi_v1.7.zip -d ~/oan-monitor
cd ~/oan-monitor
bash instalar_pi.sh
```

Use una carpeta nueva sin espacios en el nombre y con permiso de escritura. Ajuste la ruta del ZIP si lo copió a otro directorio. El instalador crea `.venv` e instala `meshcore==2.3.25` y sus dependencias; no usa sudo pip. Si faltan ruedas compatibles en ARM, el entorno puede necesitar paquetes de compilación; vea el error de pip (no se ha validado en ARM).

### USB

Conecte el companion. Revise los dispositivos:

```bash
./oan.sh devices usb
ls -l /dev/serial/by-id/ 2>/dev/null
```

Si existe un enlace `/dev/serial/by-id/...`, selecciónelo: es más estable ante reinicios que el número `/dev/ttyACM0` o `/dev/ttyUSB0`. Si el usuario no tiene permiso, inspeccione el grupo del dispositivo (`ls -l /dev/ttyACM0`, adaptando el nombre). En Raspberry Pi OS suele ser `dialout`; agréguese a ese grupo si corresponde y cierre sesión/reconecte o reinicie antes de probar:

```bash
sudo usermod -aG dialout "$USER"
```

No use chmod 777 en el puerto ni ejecute el colector como root. Cierre otras apps que usen el mismo companion.

### Bluetooth LE (opcional)

Instale BlueZ si falta y active el servicio (requiere adaptador BLE funcional):
```bash
sudo apt install bluez
sudo systemctl enable --now bluetooth
bluetoothctl show
./oan.sh devices ble
```
Si corresponde, empareje el companion siguiendo su firmware y las herramientas de BlueZ. No empareje un dispositivo que no reconoce. El setup acepta dirección BLE y PIN opcional de seis dígitos. BLE en Raspberry Pi queda pendiente de validación física; si hay problemas, utilice USB. Un firmware solo USB no anuncia BLE.

## 2. Configurar y probar

```bash
./oan.sh setup
```

Seleccione USB/BLE, el número de dispositivo o endpoint manual, radio actual / preset MeshCore Chile / perfil esperado personalizado e intervalo. La frecuencia no se escribe en el companion. Si selecciona verificación estricta, cualquier diferencia o dato ausente impide las consultas. Para Chile, el preset opcional es 927.875 MHz, BW 62.5 kHz, SF8, CR5; el operador es responsable de los parámetros autorizados en su región.

El intervalo por defecto es 4 horas (ajustable de 0.5 a 168), con solicitudes escalonadas. 

Primera prueba en primer plano, **sin guardar contraseña**:

```bash
./oan.sh run --prompt
```

La contraseña compartida de sus repetidores y el PIN BLE se solicitan sin eco. Solo se consultan repetidores propios o con su autorización. Una instalación limpia empieza sin repetidores. Durante la primera ejecución se actualiza la lista de contactos guardados en el companion. En una segunda sesión SSH (entre a `~/oan-monitor`):

```bash
./oan.sh detected
./oan.sh add --key PREFIJO_HEX_DE_UN_RPT_AUTORIZADO
./oan.sh list
```

Copie una clave pública completa o un prefijo inequívoco de **al menos 12 caracteres hexadecimales** de la lista (reemplace el ejemplo). Alternativamente utilice `./oan.sh add --name "Nombre exacto del RPT"` o indique nombre y clave. Se puede añadir un RPT aún no detectado. Los contactos por nombre se fijan a su identidad de clave completa cuando se resuelven.

Las altas/bajas/pausas se aplican en caliente y no cambian el hardware. Los cambios de endpoint, intervalo, perfil y credenciales requieren detener y reiniciar el monitor.

## 3. Visor web

En otro SSH, inicie el visor desde la misma carpeta:
```bash
./oan.sh web
```
Escucha solo en **127.0.0.1:8765** y no tiene autenticación propia. El acceso seguro remoto requiere un túnel privado. Desde Windows/Linux/macOS, puede usar SSH sin dejar el visor abierto a la LAN:

```bash
ssh -L 8765:127.0.0.1:8765 USUARIO@IP_O_NOMBRE_DE_LA_PI
```

Abra http://127.0.0.1:8765/ en su PC. Mantenga el túnel activo. En el teléfono, recomiendo Tailscale.

### Tailscale (privado)
Instale Tailscale siguiendo [las instrucciones para Linux/Raspberry Pi OS](https://tailscale.com/docs/install/linux) y conecte la Pi y el teléfono a su tailnet. Habilite HTTPS si lo solicita. Restrinja el acceso a usuarios autorizados.

```bash
sudo tailscale up
sudo tailscale serve status
sudo tailscale serve --bg 8765
sudo tailscale serve status
```

Abra la URL HTTPS que muestra Tailscale en el teléfono, con Tailscale activo. Si había otros servicios HTTPS, revise la configuración antes de modificarla. Para retirar el acceso privado al visor: `sudo tailscale serve --bg 8765 off` (revise el estado primero). No habilite Funnel, no exponga el puerto en el router y no use proxies abiertos. El visor no se conecta directamente al puerto serial y nunca controla la radio. Las fechas de los gráficos son locales al navegador.

## 4. Arranque automático (opcional)

Si la prueba funciona, detenga ambos procesos de primer plano con Ctrl+C. Para iniciar tras un corte eléctrico o reinicio **sin intervención**, el monitor necesita disponer de la contraseña autorizada. Esta edición le permite guardarla voluntariamente en un archivo privado de permisos 600, dentro de `datos/` (700).

```bash
./oan.sh credentials
./oan.sh check
./instalar_servicios.sh
```

El comando solicita confirmación, contraseña dos veces y PIN opcional; no pone secretos en argumentos, journal ni configuración general. **El archivo no está cifrado.** El usuario dueño de la estación y root pueden leerlo. Si no acepta guardar secretos en disco, utilice `./oan.sh run --prompt` manualmente tras cada reinicio. Nunca comparta este archivo o una copia de seguridad sin proteger.

El instalador de servicios necesita sudo para crear dos unidades de systemd que corren como su usuario normal (no root). Habilita e inicia ambas:
- `oan-monitor.service`: reintenta conexiones, registra datos, actualiza contactos y estado.
- `oan-web.service`: visor independiente; permite revisar historial incluso si el colector está detenido.

No instala Tailscale ni cambia permisos del puerto; compruebe primero el acceso USB/BLE como su usuario. Ante una parada solicitada, puede tardar varios minutos si está esperando respuestas por radio. Ante un error de configuración o perfil, corríjalo y reinicie; los problemas de conexión ordinarios se reintentan.

```bash
systemctl status oan-monitor oan-web --no-pager
journalctl -u oan-monitor -f
sudo systemctl restart oan-monitor
sudo systemctl stop oan-monitor
sudo systemctl start oan-monitor
sudo systemctl restart oan-web
```

Retirar servicios sin borrar datos: `./desinstalar_servicios.sh`. Para actualizar software, detenga los servicios y respalde la carpeta antes de reemplazar archivos. No instale otra instancia en la misma Pi con idénticos nombres de servicio/puerto.

## 5. Operación por SSH

Todos los comandos se ejecutan en la carpeta del programa. Use comillas alrededor del nombre exacto anunciado.

| Comando | Función |
|---|---|
| `./oan.sh detected` | Ver contactos repeater de la última lectura |
| `./oan.sh rescan` | Solicitar actualización local de contactos |
| `./oan.sh add --key ABCDEF123456` | Añadir un RPT detectado y autorizado (ejemplo ficticio) |
| `./oan.sh list` | Lista monitorizada |
| `./oan.sh poll "Nombre RPT"` | Consulta inmediata en cola |
| `./oan.sh poll "Nombre RPT" --rediscover` | Olvidar la ruta local guardada y redescubrir |
| `./oan.sh pause "Nombre RPT"` | Pausar |
| `./oan.sh resume "Nombre RPT"` | Reactivar |
| `./oan.sh remove "Nombre RPT"` | Quitar de lista, conservar historial |
| `./oan.sh alerts` | Ver límites de alerta |
| `./oan.sh alerts --min-voltage 3.5` | Ejemplo de configuración de límite; elija uno válido para su hardware |
| `./oan.sh alerts --max-temperature off` | Desactivar límite de temperatura |
| `./oan.sh alerts --no-contact-hours 12` | Alerta tras 12 horas sin respuesta |
| `./oan.sh export registro.csv` | Exportación privada a archivo nuevo |

La cola administrativa vive en la carpeta privada del usuario, no se expone en HTTP. Las solicitudes manuales son asíncronas, no se repiten después de un reinicio y pueden esperar si hay otra consulta en curso. El redescubrimiento modifica solo la ruta guardada en el companion, no el firmware del repetidor. No consulte nodos no autorizados. Los umbrales de voltaje/temperatura se dejan sin definir por defecto; la temperatura de placa no equivale necesariamente a la de la batería. No hay notificaciones sonoras en modo sin pantalla. Las alertas se muestran en web.

## 6. Datos y migración desde Windows 1.6/1.7

Detenga ambos monitores y visores antes de copiar la base de datos. Para importar historial personal, copie `datos/config.json` y `datos/telemetria.sqlite3` de Windows a `~/oan-monitor/datos/`, en una instancia cerrada. No copie la configuración de conexión Windows sin volver a ejecutar setup: el puerto COM no existe en Linux. Reconfigure endpoint, radio e intervalo; verifique los permisos de archivos nuevos (usuario de la Pi). Para compartir esta edición con otros, entregue solo el ZIP limpio. Nunca incluya `datos/`, credenciales, CSV, logs o URLs privadas.

Mantenga copias de seguridad consistentes con el colector detenido. Los CSV contienen diagnósticos y claves públicas; no son anónimos. Este monitor es de apoyo y no reemplaza protecciones eléctricas, monitorización crítica ni criterios de seguridad de cada batería.

## Pruebas

```bash
.venv/bin/python -m unittest PRUEBAS_PI PRUEBAS_WEB PRUEBAS_COMMUNITY -v
```

Las pruebas no necesitan hardware ni escritorio. Los tests de la edición de escritorio también se conservan en PRUEBAS.py (algunos requieren Tkinter). El paquete se verificó en Linux x86-64 con radios simuladas, incluyendo escritura SQLite, web HTTP, cola local, permisos y descubrimiento; la validación ARM real, Bluetooth real y arranque systemd real están pendientes.

Licencia MIT para el código y documentación. El logo OAN conserva sus condiciones independientes en BRANDING.md. Ver THIRD_PARTY.md.
