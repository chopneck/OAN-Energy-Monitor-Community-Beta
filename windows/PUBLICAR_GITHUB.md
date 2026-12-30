# Publicar OAN Energy Monitor 1.7 Community

Propuesta de publicación (aún no publicado).

1. Pruebe el ZIP en **una carpeta nueva**, sin datos de la versión 1.6. No deje dos monitores usando el mismo companion. Valide instalación, descubrimiento, medición, gráficos y acceso web.
2. Entre en https://github.com/new y cree un repositorio `oan-energy-monitor` en su cuenta, inicialmente privado para una revisión final. Descripción sugerida: *Independent battery and telemetry monitoring for MeshCore repeaters — OAN / CD3OTG*.
3. Extraiga nuevamente el ZIP original en una carpeta limpia dedicada al repositorio. Suba el código, scripts, logo, documentación y pruebas, incluyendo los archivos ocultos `.gitignore` y `.github/workflows/tests.yml`. No suba el ZIP como único archivo del repositorio.
4. Compruebe que **no** se han incluido `datos/`, `.venv/`, bases de datos, CSV, contraseñas, claves privadas, datos reales de repetidores ni capturas de la instalación personal. Revise la licencia MIT y el aviso sobre el logo OAN.
5. Si usa Git, desde la carpeta limpia:

```powershell
git init
git add .
git status
git diff --cached --stat
git commit -m "OAN Energy Monitor 1.7.0 Community Edition"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/oan-energy-monitor.git
git push -u origin main
```

   Sustituya TU_USUARIO por su cuenta. Autentíquese mediante el mecanismo de Git/GitHub que use normalmente, no ponga tokens en el código ni comandos compartidos. Los comandos asumen un repositorio remoto vacío. Si el ZIP se sube mediante web, incluya los archivos ocultos y compruebe el workflow en la pestaña Actions.

6. Revise que las pruebas de Actions se ejecuten correctamente. Tras validación en Windows y aprobación de la licencia y del logo, haga público el repositorio si desea distribuir el código.
7. En **Releases → Draft a new release**, cree la etiqueta `v1.7.0`, título **OAN Energy Monitor 1.7.0 — Community Edition**, añada los cambios de CHANGELOG.md y adjunte el ZIP limpio de la versión como archivo descargable. Si no se han hecho pruebas reales de la edición, marque la publicación como pre-release.
8. Comparta el enlace de la publicación, no el de su visor privado. Use Issues para recibir sugerencias y reportes de la comunidad.

Documentación de GitHub:
- https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository
- https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository
