# OAN Energy Monitor

**Monitorización energética y telemetría de repetidores MeshCore**  
Onsite Adventure Network (OAN) · Patricio Cabané Toledo — CD3OTG · Chile

[English](README.en.md) · [Registro de cambios](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md)

![Logo OAN](logo_oan.png)

OAN Energy Monitor permite supervisar repetidores propios o autorizados utilizando un companion MeshCore. Conserva un historial local de voltaje, temperatura reportada, respuesta y diagnóstico de red; funciona independientemente de CoreScope y no requiere un servidor externo de telemetría.

## Elegir edición

| Edición | Instalación | Estado |
| --- | --- | --- |
| **Windows Community 1.7.1** | [Guía](windows/README.md) | Beta: pruebas automatizadas |
| **Raspberry Pi 1.7.0-pi.1** | [Guía](raspberry-pi/README.md) | Pre-release: pendiente validación ARM/USB/BLE real |
| **Docker 1.7.0-docker.1** | [Guía](docker/README.md) | Pre-release: build y smoke test HTTP en CI aprobados; pendiente hardware real |

Después de publicar, los archivos ZIP de cada edición estarán en **Releases**. Descargue el archivo correspondiente a su plataforma y descomprímalo en una carpeta nueva. No es necesario descargar o instalar las tres ediciones.

## Funciones

- Companion USB o Bluetooth LE (según firmware y plataforma).
- Consultas de estado y telemetría, con rutas guardadas y recuperación por múltiples saltos.
- Detección de repetidores mediante los contactos/adverts recibidos por el companion. Solo se monitorizan nodos seleccionados y autorizados.
- Intervalo configurable, 4 horas por defecto; consulta manual, pausa y retiro de la lista con historial preservado.
- Registro SQLite, voltaje, temperatura reportada, alertas configurables, gráficos históricos, exportación CSV.
- Visor web privado de solo lectura; acceso remoto mediante Tailscale Serve o túnel SSH.
- Perfil de radio existente o verificación opcional de parámetros regionales, con preset MeshCore Chile. El programa no modifica el firmware ni configura la radio.

## Privacidad y operación responsable

El visor web está diseñado para acceso privado; no lo exponga a Internet ni use Tailscale Funnel o redirecciones públicas del puerto. En Linux headless y Docker, la opción de guardar credenciales para arranque desatendido es explícita y utiliza archivos de permisos restringidos, no cifrados. Los valores de voltaje no representan por sí solos un porcentaje de carga ni sustituyen las protecciones eléctricas.

Nunca incluya en un issue o pull request información privada de estaciones, contraseñas, PIN, claves privadas, configuraciones, CSV completos, bases SQLite, rutas o URLs privadas. Use datos sintéticos. Respete la configuración y normativa RF local y consulte solo repetidores propios o autorizados.

## Estado del proyecto y contribuciones

La versión 1.6 fue confirmada en una estación operativa Windows y mediante Tailscale desde un teléfono por el autor. Las tres ediciones 1.7 cuentan con pruebas automatizadas sintéticas. Aún no se consideran versiones finales: la edición comunitaria 1.7 necesita pruebas sobre hardware, la edición Raspberry Pi requiere validación ARM y la Docker ya pasó la construcción y el smoke test HTTP en CI Linux, pero requiere validación con dispositivos reales. Las pruebas no sustituyen una validación de terreno.

Las tres carpetas contienen las ediciones originales, con sus propias instrucciones y tests. Se preservan separadas para no alterar el código de los paquetes ya generados; una consolidación del núcleo compartido será una mejora futura.

Reporte incidencias y sugiera mejoras mediante GitHub Issues. Consulte [CONTRIBUTING.md](CONTRIBUTING.md) y [SECURITY.md](SECURITY.md).

Código y documentación: [MIT](LICENSE). Identidad visual OAN: [condiciones independientes](BRANDING.md). [Dependencias de terceros](THIRD_PARTY.md). Herramienta comunitaria independiente, no un producto oficial de MeshCore o Tailscale.
