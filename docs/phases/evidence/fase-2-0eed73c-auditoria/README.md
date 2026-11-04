# Evidencia de auditoría — 0eed73c

Dictamen: **CAMBIOS REQUERIDOS** por pruebas faltantes de wrappers MCP públicos. Gate sin mutaciones: **715 passed, 0 skips, 75 snapshots, 99.18%**.

- [Informe](../../FASE-2-AUDITORIA-0eed73c.md).
- [Matriz por función](../../FASE-2-AUDITORIA-0eed73c-MATRIZ.md).
- `test.log`, `lint.log`, `check-leaks.log`: salidas del clon limpio con venv nuevo.
- `environment.json`, `dependencies.txt`, `git-state.txt`: identidad del entorno y SHA.
- `inventory.json`: inventario AST de funciones nuevas/modificadas del rango solicitado.
- `function-execution.json`: referencias seleccionadas, base de evidencia y número de tests que ejecutaron el cuerpo por marcador.
- `matrix-analysis.json`: resultado bruto del rastreo; “unobserved” también incluye subprocess/migraciones/fixtures fuera del alcance del instrumento. La matriz revisada resuelve esas limitaciones; no son hallazgos automáticos.
- `marker-counts.json`, `coverage-summary.json`: conteos y cobertura por capa.
- `mutations.json`, `mutations-run.log` y logs focales: controles de regresión en un segundo clon, restaurado después.
- `snapshot-justification-history.txt`: justificación escrita conservada en el historial del reporte de Fase 2.

Se sustituyeron rutas personales, de clones temporales, entorno Python y runtime por marcadores (`<REPO>`, `<CLEAN-CLONE>`, `<MUTATION-CLONE>`, `<SITE-PACKAGES>`, `<PYTHON-STDLIB>`, `<RUNTIME>`) y UUID efímeros por `<UUID>`. Se preservaron comandos, resultados y aserciones diagnósticas. Los valores sintéticos de pruebas negativas no son credenciales de producción.

`SHA256SUMS` contiene los hashes de los archivos de evidencia. Verificación:

```bash
sha256sum -c SHA256SUMS
```
