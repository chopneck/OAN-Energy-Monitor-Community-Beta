# Contribuir / Contributing

Gracias por ayudar a OAN Energy Monitor. / Thank you for helping.

1. Reporte versión, plataforma y firmware MeshCore, tipo de transporte y pasos reproducibles. / Include version, platform, firmware, transport and reproduction steps.
2. No comparta contraseñas, PIN, claves privadas, información operacional no autorizada, bases de datos ni CSV privados. / Do not share secrets or private operational data.
3. Use datos sintéticos y nodos autorizados. / Use synthetic fixtures and authorized repeaters only.
4. Especifique la variante afectada: windows, raspberry-pi o docker. / Specify affected variant.
5. Ejecute sus pruebas antes de abrir un PR. / Run the corresponding tests before opening a PR.

```bash
# From the relevant edition directory / desde su carpeta
# Windows:
python -m unittest PRUEBAS PRUEBAS_WEB PRUEBAS_COMMUNITY -v
# Pi:
python -m unittest PRUEBAS_PI PRUEBAS_WEB PRUEBAS_COMMUNITY -v
# Docker:
python -m unittest PRUEBAS_DOCKER PRUEBAS_PI PRUEBAS_WEB PRUEBAS_COMMUNITY -v
```

Las contribuciones de código deben ser compatibles con MIT y las dependencias adicionales deben identificarse. / Code contributions must be MIT compatible and identify any additional dependencies. Do not alter the private read-only viewer model without explicit review.
