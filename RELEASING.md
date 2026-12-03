# Cómo se publica una versión

La publicación la hace el workflow `release.yml` con **Trusted Publishing**: GitHub y los índices se reconocen sin tokens ni contraseñas.

- **Al subir un tag `v*`:** corre las pruebas, publica en [TestPyPI](https://test.pypi.org/project/deepzide-contable/), instala el paquete desde allí para comprobarlo y, si todo está bien, publica en [PyPI](https://pypi.org/project/deepzide-contable/).
- **Al correrlo a mano** (**Actions → release → Run workflow**): es un ensayo que publica solo en TestPyPI. Cuando después se sube el tag de esa misma versión, TestPyPI ya la tiene y el workflow sigue de largo hasta PyPI.

## Una sola vez: registrar los publicadores de confianza

1. En PyPI y en TestPyPI (son cuentas separadas), con la cuenta del autor y 2FA activado: **Your account → Publishing → Add a new pending publisher → GitHub**.
2. Completar, igual en los dos salvo el environment:

   | Campo | PyPI | TestPyPI |
   |---|---|---|
   | PyPI project name | `deepzide-contable` | `deepzide-contable` |
   | Owner | `deepzide` | `deepzide` |
   | Repository name | `deepzide-contable-python` | `deepzide-contable-python` |
   | Workflow name | `release.yml` | `release.yml` |
   | Environment name | `pypi` | `testpypi` |

3. En GitHub, en el repo (lo hace un administrador): **Settings → Environments → New environment**, uno `pypi` y otro `testpypi`. Recomendado: en `pypi`, en *Deployment protection rules*, exigir la aprobación de un responsable antes de publicar; `testpypi` puede quedar sin aprobación.
4. Con la primera publicación, cada proyecto queda creado a nombre de la cuenta que registró el publicador. Después, en PyPI, en **Manage → Collaborators**, se agrega como *Owner* o *Maintainer* una cuenta de DeepZide.

## Cada versión

1. Subir la versión en `pyproject.toml` (`version`) y en `src/deepzide_contable/__init__.py` (`__version__`); el workflow falla si no coinciden con el tag.
2. Anotar los cambios en `CHANGELOG.md`.
3. Commit en `main` con el CI en verde.
4. Crear y subir el tag:

   ```bash
   git tag v1.0.0rc1
   git push origin v1.0.0rc1
   ```

5. El workflow corre las pruebas, construye el paquete, lo publica en TestPyPI y lo instala desde allí. Si el environment `pypi` pide aprobación, espera a que alguien la dé en **Actions**; después publica en https://pypi.org/project/deepzide-contable/.

Una versión publicada no se puede reemplazar, ni en PyPI ni en TestPyPI: un error se corrige con una versión nueva.
