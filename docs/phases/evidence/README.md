# Evidencia de verificación

Estos archivos son registros históricos **saneados**, no capturas byte a byte.
Se conservan comandos, resultados, conteos, cobertura y errores observados;
las rutas locales se sustituyen por los siguientes marcadores:

| Marcador | Significado |
|---|---|
| `<REPO>` | Raíz del checkout del desarrollador |
| `<CHECKOUT>` | Raíz de un clon temporal de verificación |
| `<TMP>` | Directorio temporal; el caché de pip omite identificadores aleatorios |
| `<SITE_PACKAGES>` | Directorio de paquetes del entorno Python |
| `<PYTHON>` | Instalación local del intérprete Python |
| `<RUNTIME>` | Directorio del runtime del usuario (socket de Podman) |

Los archivos `*.py.txt` también son evidencia saneada: antes de reutilizarlos,
reemplazar los marcadores por rutas del entorno de destino. Los hashes de
`tree-proof.json` describen el árbol auditado en el SHA indicado, no estos
archivos tras su saneamiento; no se recalculan como si fueran evidencia nueva.

Para futuras verificaciones, versionar un resumen con SHA, comandos, códigos
de salida, conteos, cobertura y errores relevantes. Publicar logs extensos
como artefactos de CI o adjuntos del MR y enlazarlos desde el reporte, indicando
su retención cuando corresponda. Sanear también esos archivos antes de subirlos:
usuarios, rutas locales, credenciales, tokens y datos privados. Conservar solo
los fragmentos de traceback necesarios para explicar el fallo.

Esta edición conserva los logs históricos para mantener los enlaces y el
contexto de auditoría. No elimina las versiones anteriores del historial Git.
