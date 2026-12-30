# OAN Energy Monitor · Community Edition 1.7.1

[English documentation](README.en.md) · [Publicación en GitHub](PUBLICAR_GITHUB.md) · [Cambios](CHANGELOG.md)

OAN Energy Monitor registra la telemetría de repetidores MeshCore autorizados mediante un companion conectado al PC. Permite supervisar la autonomía de instalaciones solares y remotas sin depender de CoreScope, MQTT ni servidores externos. Proyecto de **Patricio Cabané Toledo — CD3OTG / Onsite Adventure Network (OAN), Chile**.

![Logo OAN](logo_oan.png)

## Funciones

- Companion MeshCore por USB serial o Bluetooth LE.
- Registro SQLite local de voltaje, temperatura reportada, estado, disponibilidad y diagnósticos.
- Consulta de repetidores con rutas guardadas o mediante múltiples saltos; recuperación por flood cuando corresponde.
- Detección de repetidores por adverts recibidos y guardados en el companion. Solo los seleccionados se incorporan al monitor.
- Intervalo configurable (4 horas por defecto), consultas puntuales, pausa y eliminación de la monitorización sin borrar el historial.
- Gráficos históricos de 1, 7, 30, 90 o 365 días; valores anteriores claramente marcados cuando falta una nueva medición.
- Alertas de bajo voltaje, temperatura alta y ausencia de respuesta, con límites configurables.
- Exportación CSV y visor web adaptable a móviles, de solo lectura.
- Compatibilidad con el perfil de radio existente o verificación opcional de parámetros. Nunca cambia el firmware ni la configuración RF.
- Instalación limpia: no contiene nombres, claves, contraseñas ni registros de una estación real.

## Requisitos

- Windows 10/11 (plataforma objetivo), Python 3.10 o superior con Tcl/Tk y lanzador `py`. La versión 1.6 se validó con un PC Windows y radios reales por el autor; esta edición comunitaria se probó automáticamente sin hardware y necesita validación adicional en Windows y en distintas redes.
- Companion MeshCore con firmware USB serial o BLE, configurado previamente para la red local autorizada. No es un programa para flashear radios.
- Repetidores propios o autorizados cuyo firmware responda a las solicitudes de estado/telemetría. Esta edición utiliza una contraseña común en memoria por sesión; no almacena PIN ni contraseña en el archivo de configuración.
- Internet para descargar las dependencias por primera vez; no para registrar telemetría local. Se fija la versión de la biblioteca `meshcore==2.3.25`; las dependencias transitivas las instala pip.
- Para Bluetooth se requiere adaptador compatible; algunas radios solo tienen firmware USB. Cierre otras aplicaciones que usen el mismo companion.

## Instalación (Windows)

1. Descargue el ZIP de la versión publicada en GitHub Releases, o el ZIP de código fuente. Extraiga **todos** los archivos en una carpeta con permiso de escritura, por ejemplo `Documentos\OAN_Energy_Monitor`. No ejecute desde el interior del ZIP.
2. Si no tiene Python, descárguelo de [python.org](https://www.python.org/downloads/windows/), con Tcl/Tk y lanzador `py`.
3. Ejecute **INSTALAR_WINDOWS.bat**. Crea un entorno virtual `.venv` en la misma carpeta e instala las dependencias, sin necesidad de administrador. Si falla, revise el mensaje, la conexión a Internet y vuelva a ejecutar.
4. Ejecute **INICIAR_WINDOWS.bat**. Se abrirá el monitor. En futuras sesiones no hace falta repetir la instalación.

Alternativa desde PowerShell, en la carpeta del programa:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

### Primer inicio

1. Guarde un perfil en **Asistente / radio**. Puede usar la configuración existente del companion (válida para cualquier red compatible correctamente configurada), o verificar cuatro parámetros: frecuencia en MHz, BW en kHz, SF y CR. Existe un preset opcional de **MeshCore Chile: 927.875 / 62.5 / SF8 / CR5**; no es un valor universal. El programa no establece ni valida la legalidad de la radio; el operador debe respetar la normativa y configuración de su red. Si elige verificación estricta, una diferencia o dato ausente impide iniciar consultas.
2. Seleccione **USB** o **Bluetooth** y pulse **Buscar dispositivos**. Identifique su radio, no cualquier otro dispositivo de la lista. Para BLE, use su PIN de seis dígitos si es necesario. También puede introducir el puerto o dirección manualmente.
3. Indique el intervalo (0,5–168 horas, usando punto decimal) y la contraseña de sus repetidores. Pulse **Iniciar monitor**. Con cero repetidores, el monitor puede leer la lista local de contactos, sin solicitar telemetría al aire.
4. Pulse **RPT detectados** y seleccione solo los repetidores propios o autorizados. Si no aparecen, espere un advert o añada el contacto por nombre exacto o clave pública en **Editar / añadir repetidor** (detenga el monitor para editar manualmente). El companion debe aceptar y guardar los adverts, mediante su configuración de contactos.
5. Consulte un repetidor seleccionado con **Consultar seleccionado ahora**. Si cambió la topología y es necesario, el botón **Redescubrir ruta y consultar** solicita redescubrir la ruta de ese contacto. Puede modificar la ruta guardada en su companion; no modifica el repetidor.
6. Configure umbrales adecuados al hardware en **Configurar alertas**. Los límites de voltaje y temperatura vienen desactivados por defecto. La temperatura reportada por el dispositivo no implica que sea la temperatura de la batería. El voltaje no equivale necesariamente a un porcentaje de carga.

El monitor ejecuta las consultas en serie y las distribuye temporalmente para reducir el tráfico. La frecuencia de consultas, reintentos, tráfico concurrente y rutas afectan el tiempo real de respuesta; evite saturar canales y no consulte nodos de terceros sin autorización. Una ausencia de respuesta puede deberse a la ruta o al companion, no necesariamente a que el repetidor esté apagado.

### Visor web local y remoto (opcional)

Con el monitor en marcha, ejecute **INICIAR_WEB.bat** en la misma carpeta. Abra [http://127.0.0.1:8765](http://127.0.0.1:8765). El visor lee los datos cada 30 segundos; no permite iniciar consultas ni controlar la radio. Si el monitor está detenido, el historial sigue visible. Las fechas de tablas y gráficos se muestran en la zona horaria del navegador; los textos de alertas usan la zona horaria del PC monitor.

Para acceder desde el teléfono u otro equipo de confianza, use **Tailscale Serve** (no Funnel):
1. Instale [Tailscale](https://tailscale.com/download) en ambos equipos, con acceso a la misma tailnet privada. Habilite HTTPS si Tailscale lo solicita y restrinja los permisos de acceso de la tailnet a quienes deban consultar datos.
2. En PowerShell en el PC monitor:

```powershell
tailscale serve status
tailscale serve --bg 8765
tailscale serve status
```

3. Abra en el teléfono, con Tailscale activo, la URL HTTPS que informa Serve. Si ya existe otro servicio publicado en el mismo puerto HTTPS, revise la configuración existente antes de cambiarla.
4. Para desactivar esta publicación del visor: `tailscale serve --bg 8765 off` (revise antes `tailscale serve status`).

El visor escucha **solo en 127.0.0.1**. No abra puertos del router ni habilite Tailscale Funnel ni un proxy público. No incluye autenticación propia: comparte los datos con quien tenga acceso al visor mediante una ruta autorizada. El acceso en una tailnet depende de sus reglas; no asuma que todos los usuarios de la tailnet deben ver esos datos. El PC necesita permanecer encendido, sin suspensión, con monitor, visor, radio e Internet activos para acceso remoto.

Referencia oficial: [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve).

## Datos, privacidad y copias de seguridad

- `datos/config.json`: configuración de conexión, intervalo, perfil, lista de repetidores y alertas. No guarda PIN ni contraseña RPT.
- `datos/telemetria.sqlite3`: mediciones y diagnósticos, incluyendo identificadores, rutas y datos del companion.
- `datos/estado_web.json`: estado y hora de actualización del monitor.
- `datos/logo_oan.png`: logo personalizado opcional.
- Los CSV incluyen detalles técnicos y claves públicas; no son exportaciones anonimizadas. No publique `datos/`, CSV, registros, capturas con credenciales ni direcciones de acceso privado. El visor web filtra claves, endpoints y JSON internos, pero muestra nombres de repetidores y datos operacionales: úselo de forma privada.
- Detenga el monitor y cierre el visor antes de respaldar la carpeta `datos/`. Eliminar un RPT de la lista de seguimiento no borra los registros previos.

### Actualizar desde OAN Energy Monitor 1.6

1. Mantenga la instalación 1.6 intacta y haga respaldo de `datos/` con el programa y visor cerrados.
2. Extraiga 1.7 en **otra carpeta**. Para continuar con sus mediciones personales, copie su carpeta `datos/` allí (solo a su instalación privada; jamás al repositorio). Para probar una instalación de comunidad limpia, no la copie.
3. Instale las dependencias, abra el monitor, confirme el perfil de radio en el asistente y seleccione el companion. La base de datos conserva su formato y los registros previos.
4. Cierre el visor de la versión anterior antes de iniciar el nuevo servidor en el puerto 8765. Si se utiliza Tailscale Serve en ese puerto, el mismo destino local puede servir el visor nuevo. No conecte simultáneamente ambas versiones al mismo companion.

## Pruebas sin radio

```powershell
.\.venv\Scripts\python.exe -m unittest PRUEBAS PRUEBAS_WEB PRUEBAS_COMMUNITY -v
```

60 pruebas sintéticas cubren decodificación, transporte simulado, rutas, descubrimiento, alertas, migración, privacidad del API y perfiles regionales. No transmiten LoRa ni necesitan claves reales. El flujo incluye CI de GitHub Actions para Windows; permite verificar Python 3.12 y 3.14 en Windows. Este software no sustituye las comprobaciones de seguridad de sistemas críticos ni la supervisión de baterías con hardware apropiado.

## Licencia y contribuciones

Código y documentación: [MIT](LICENSE). La [identidad gráfica OAN](BRANDING.md) se trata aparte. Las [dependencias](THIRD_PARTY.md) conservan sus licencias. Se agradecen reportes y mejoras mediante Issues y Pull Requests, sin datos operacionales privados. Consulta las [pautas de contribución](CONTRIBUTING.md).

Interfaz de escritorio y web en español; documentación disponible en español e inglés. El instalador es un script por lotes, no un EXE autónomo. Linux, macOS y otras configuraciones de radio no se han validado con hardware en esta versión.
