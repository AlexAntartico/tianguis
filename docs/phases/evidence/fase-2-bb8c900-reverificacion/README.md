# Evidencia de reverificación — bb8c900

- `make-test.log`: gate base, 687 passed; no incluye sondeos adicionales.
- `lint-check-leaks.log`: gate base de lint y secretos.
- `make-up.log` y `compose-health.txt`: arranque y salud de los servicios.
- `grep-logs.txt`: tres coincidencias de nombres de archivo, no credenciales.
- `markers.json`: conteos por tipo de prueba de la suite base.
- `inventory.json`: 85 funciones de producción diferentes de fase-1.
- `probe-red.log`: fallo esperado del sondeo que exige SCHEMA_VIOLATION.
- `probe_postgres_text.py.txt`: reproducer original, sin corrección de producción.

Para reproducir R2-01, en un clon temporal de bb8c900 con dependencias
instaladas y socket de contenedores disponible, copia el reproducer a
`tests/integration/test_reaudit_probe.py` y ejecuta:

```bash
DOCKER_HOST="unix://${XDG_RUNTIME_DIR}/podman/podman.sock" TESTCONTAINERS_RYUK_DISABLED=true TIANGUIS_REQUIRE_CONTAINERS=1 python -m pytest -q -s tests/integration/test_reaudit_probe.py
```

Resultado actual esperado: un test fallido porque los cinco datos con NUL
responden INTERNAL, aunque la publicación normal crea un anuncio pending.
El fichero .txt no se incorpora a la suite normal; la corrección debe agregar
los casos U/I/R permanentes indicados en el informe.

Se sanearon rutas personales y el UUID sintético del agente creado por el
sondeo. No se alteraron códigos de respuesta, conteos ni diagnósticos.
Las dependencias se reutilizaron; el gate ejecutó código de un clon limpio.
No es evidencia de un pipeline remoto.
