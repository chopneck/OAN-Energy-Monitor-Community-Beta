# Contribuciones / Contributing

Gracias por colaborar con OAN Energy Monitor. / Thank you for contributing!

- Utilice Issues para errores y propuestas; indique versión, sistema operativo, versión de Python/meshcore y firmware, tipo de conexión y pasos para reproducir. / Use Issues for bugs and proposals with version, OS, Python/meshcore and firmware version, transport and reproducible steps.
- No adjunte contraseñas, PIN, claves privadas, direcciones de Tailscale, archivos `datos/`, CSV completos ni registros con detalles de su red. / Never include credentials, PINs, private keys, private URLs, station databases or unsanitized logs.
- Use datos sintéticos para pruebas; no transmita ni consulte repetidores ajenos sin autorización. / Use synthetic fixtures, and only query repeaters you are authorized to monitor.
- Ejecute `python -m unittest PRUEBAS_DOCKER PRUEBAS_PI PRUEBAS_WEB PRUEBAS_COMMUNITY -v` antes de enviar un PR. / Run this command before submitting a pull request.
- Mantenga el visor de solo lectura y no añada funciones que expongan datos privados sin una evaluación y consentimiento explícitos. / Preserve the read-only viewer and private access design.
- Las contribuciones de código deben ser compatibles con MIT, e identificar correctamente cualquier dependencia adicional. / Code contributions must be MIT-compatible and identify added dependencies.

For a suspected security vulnerability, avoid posting sensitive details publicly. Use GitHub private vulnerability reporting if enabled by the maintainer, or contact the maintainer privately.
