# Guía de configuración GitLab + PyPI para `tianguis`

Fuentes verificadas el 2026-10-20 (hora de Ciudad de México). Lo que no pude confirmar en docs oficiales está marcado **NO VERIFICADO**.

## 0. Disponibilidad de nombres (consultado 2026-10-20)
| Nombre | pypi.org/pypi/<n>/json | test.pypi.org/pypi/<n>/json |
|---|---|---|
| tianguis | 404 (no existe) | 404 (no existe) |
| tianguis-mcp | 404 (no existe) | 404 (no existe) |

Advertencia: PyPI normaliza nombres (PEP 503: `-`, `_`, `.` y mayúsculas equivalen) y puede rechazar nombres demasiado parecidos a proyectos existentes o prohibidos; un 404 no garantiza que la subida se acepte (**NO VERIFICADO** el algoritmo exacto de similitud). 404 tampoco reserva nada.

## 1. Crear el proyecto en GitLab.com
1. New project > Create blank project > nombre `tianguis`, visibilidad **Private**, sin README (subiremos el nuestro).
2. Copia los archivos de este paquete a la raíz; sustituye `CAMBIAR` en `CODEOWNERS`, `pyproject.toml`, `SECURITY.md`.
3. Licencia: deja el placeholder hasta decidir.
   - **Apache-2.0**: permisiva, concesión de patentes, máxima adopción; terceros pueden ofrecer el servidor como SaaS cerrado.
   - **AGPL-3.0**: copyleft de red; quien ofrezca una versión modificada como servicio debe publicar sus cambios. Protege contra SaaS cerrados, pero frena adopción corporativa.
   Como tianguis *es* un servicio de red, AGPL es la única que cierra el "hueco SaaS".

## 2. Rama `main` protegida
Settings > Repository > Protected branches > `main`:
- Allowed to merge: Maintainers. Allowed to push and merge: **No one** (todo vía MR).
- Allowed to force push: **desactivado**.
- (Premium) "Require approval from code owners".
Docs: https://docs.gitlab.com/user/project/repository/branches/protected/

## 3. Aprobaciones de MR — Free vs Premium (verificado)
- **Free**: cualquiera con permisos puede aprobar, pero las aprobaciones son **opcionales y no impiden el merge**.
- **Premium/Ultimate**: aprobaciones **obligatorias**, reglas, mínimo de aprobadores, usar CODEOWNERS, impedir que el autor apruebe.
Fuente: https://docs.gitlab.com/user/project/merge_requests/approvals/
- Con Free, la única barrera real es: nadie puede hacer push a `main` + solo Maintainers hacen merge. Mantén a los contribuidores externos sin rol (MR desde fork).
- Opción: el programa **GitLab for Open Source** otorga beneficios de tier superior a proyectos públicos elegibles (requisitos **NO VERIFICADOS** aquí; ver https://about.gitlab.com/solutions/open-source/ — no es docs.gitlab.com).

## 4. "Pipelines must succeed"
Settings > Merge requests > Merge checks > **Pipelines must succeed**. Disponible en Free (**NO VERIFICADO** el tier en esta sesión; ver https://docs.gitlab.com/user/project/merge_requests/auto_merge/).

## 5. CODEOWNERS
Archivo `CODEOWNERS` en la raíz (o `.gitlab/`, `docs/`). La función Code Owners es **Premium/Ultimate** (verificado: https://docs.gitlab.com/user/project/codeowners/). En Free el archivo no hace obligatoria ninguna aprobación; sirve como documentación.

## 6. Variables CI/CD protegidas y enmascaradas
Settings > CI/CD > Variables:
- **Protect variable**: solo disponible en pipelines de ramas/tags protegidos.
- **Visibility**: Visible, Masked (por defecto desde 18.3) o **Masked and hidden**.
Fuente: https://docs.gitlab.com/ci/variables/
- Con Trusted Publishing **no necesitas ningún token de PyPI**. No guardes `PYPI_TOKEN`.

### Forks
- Un MR desde un fork crea una pipeline que **corre en el fork**, con la configuración, recursos y variables **del fork**; no ve las variables del padre.
- Un miembro del padre puede lanzarla en el proyecto padre (usa variables y runners del padre y el `.gitlab-ci.yml` de la rama del fork): GitLab exige aceptar una advertencia porque el MR puede contener código malicioso que robe secretos. **Revisa el diff (sobre todo `.gitlab-ci.yml`, Makefile, conftest.py) antes.**
- Se puede desactivar con la API (`ci_allow_fork_pipelines_to_run_in_parent_project`).
Fuente: https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/

## 7. Límites del tier Free en GitLab.com (verificados)
| Límite | Valor | Fuente |
|---|---|---|
| Compute minutes | 400/mes por namespace Free | https://docs.gitlab.com/ci/pipelines/compute_minutes/ |
| Cost factor Linux small (default) | 1 (medium 2, large 3) | ídem |
| Proyectos públicos en GitLab for Open Source | factor 0.5 | ídem |
| Almacenamiento | 10 GiB por proyecto (repo + LFS) | https://docs.gitlab.com/user/storage_usage_quotas/ |
| Usuarios | máx. 5 usuarios únicos en namespaces privados de nivel superior Free; si se excede, read-only | https://docs.gitlab.com/user/free_user_limit/ |
| Artefactos | 1 GB comprimido; caducan a 30 días por defecto | https://docs.gitlab.com/user/gitlab_com/ |
| Jobs por pipeline | 500 (Free) | ídem |
| Pipeline schedules | 10 por proyecto (Free) | ídem |

Si el límite de 5 usuarios aplica también a proyectos públicos: la doc lo describe para namespaces privados (**NO VERIFICADO** para públicos con detalle).
Con 400 min/mes y dind (lento), limita la integración a MRs y `main`, y usa `interruptible`.

## 8. Runners compartidos (GitLab-hosted)
Habilitados por defecto en GitLab.com; Linux x86-64 small en Google Cloud `us-east1`. Settings > CI/CD > Runners > "Enable instance runners". Las cuentas nuevas pueden requerir verificación de identidad/tarjeta para usarlos (**NO VERIFICADO** en esta sesión). Docs: https://docs.gitlab.com/ci/runners/

## 9. testcontainers con docker:dind
Ver job `integration` en `.gitlab-ci.yml`. Basado en la doc oficial de Testcontainers para GitLab CI (https://golang.testcontainers.org/system_requirements/ci/gitlab_ci/):
- Servicio `docker:dind` con `command: ["--tls=false"]` (Docker retrasa el arranque si la API escucha en red sin TLS).
- `DOCKER_HOST=tcp://docker:2375`, `DOCKER_TLS_CERTDIR=""`, `DOCKER_DRIVER=overlay2`.
- `TESTCONTAINERS_HOST_OVERRIDE`: los puertos mapeados quedan en el host `docker` (el servicio); la doc lo exige para socket montado (`host.docker.internal`). El valor `docker` para dind es mi deducción — **NO VERIFICADO** en la doc de Python.
- Los runners hospedados de GitLab.com permiten `privileged` para dind (**NO VERIFICADO** en esta sesión; ver https://docs.gitlab.com/ci/docker/using_docker_build/).
- **Ryuk**: limpia contenedores al terminar; normalmente funciona en dind. Si falla, `TESTCONTAINERS_RYUK_DISABLED=true` (el job es efímero). Nombre de variable para testcontainers-python **NO VERIFICADO** en esta sesión.
- Variante con TLS (puerto 2376, `DOCKER_TLS_CERTDIR=/certs`, `DOCKER_CERT_PATH`, `DOCKER_TLS_VERIFY=1`): documentada por GitLab para builds Docker; no la usamos aquí (**NO VERIFICADA** con testcontainers).

## 10. PyPI
1. Crea cuenta en https://pypi.org y otra separada en https://test.pypi.org (son independientes). Activa **2FA** (obligatorio para subir; preferible WebAuthn/llave). **NO VERIFICADO** en esta sesión el texto exacto de la política 2FA; ver https://pypi.org/help/#twofa
2. **No existe reserva formal de nombres.** Un *pending publisher* "no crea el proyecto ni reserva el nombre hasta que se usa para publicar"; si otro registra el nombre antes, tu pending publisher queda invalidado (verificado: https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/). → Publica el primer rc pronto.
3. Pending publisher (Account > Publishing > GitLab): proyecto PyPI `tianguis`, namespace GitLab, proyecto `tianguis`, ruta `.gitlab-ci.yml`, environment `pypi` (en TestPyPI: `testpypi`). Solo se admite **gitlab.com**, no instancias self-managed (verificado, misma fuente).
4. Flujo (verificado: https://docs.pypi.org/trusted-publishers/using-a-publisher/): el job pide un token OIDC con `id_tokens` (`PYPI_ID_TOKEN` con `aud: pypi`, o `TESTPYPI_ID_TOKEN` con `aud: testpypi`) y `twine upload` sin token lo **intercambia** por un token de PyPI de corta duración. Para TestPyPI: `twine upload --repository testpypi`.
   - `uv publish` con Trusted Publishing en GitLab: **NO VERIFICADO** (la doc de PyPI solo muestra twine).
5. Proceso de release:
   - Protege tags `v*` (Settings > Repository > Protected tags, solo Maintainers).
   - Crea environments `testpypi` y `pypi`. *Protected environments* (aprobación de despliegue) son Premium según mi conocimiento — **NO VERIFICADO**; en Free compensa con tags protegidos + `when: manual` + `$CI_COMMIT_REF_PROTECTED`.
   - `git tag v0.1.0rc1 && git push --tags` → TestPyPI. Prueba `pip install -i https://test.pypi.org/simple/ tianguis`.
   - `v0.1.0` → job manual a PyPI.
   - La versión de `pyproject.toml` debe coincidir con el tag (sin la `v`).

## 11. Validación local hecha
- `.gitlab-ci.yml` parsea como YAML; `pyproject.toml` parsea con `tomllib`.
- **No** se ejecutó el CI Lint de GitLab (requiere proyecto/API autenticada). Hazlo en Build > Pipeline editor > Validate.

## 12. Pendientes antes de hacer público
Elegir licencia y añadir `LICENSE` + campo `license` en pyproject; README; revisar historial por secretos; cambiar visibilidad a Public; solicitar GitLab for Open Source si aplica.
