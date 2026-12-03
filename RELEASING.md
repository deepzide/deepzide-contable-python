# Cómo se publica una versión

La publicación en PyPI la hace el workflow `release.yml` al subir un tag `v*`, con **Trusted Publishing**: GitHub y PyPI se reconocen sin tokens ni contraseñas.

## Una sola vez: registrar el publicador de confianza

1. En PyPI, con la cuenta del autor (con 2FA activado): **Your account → Publishing → Add a new pending publisher**.
2. Completar:
   - **PyPI project name:** `deepzide-contable`
   - **Owner:** `deepzide`
   - **Repository name:** `deepzide-contable-python`
   - **Workflow name:** `release.yml`
   - **Environment name:** `pypi`
3. En GitHub, en el repo (lo hace un administrador): **Settings → Environments → New environment** `pypi`. Recomendado: en *Deployment protection rules*, exigir la aprobación de un responsable antes de publicar.
4. Con la primera publicación, el proyecto queda creado en PyPI a nombre de la cuenta que registró el publicador. Después, en **Manage → Collaborators**, se agrega como *Owner* o *Maintainer* una cuenta de DeepZide.

## Cada versión

1. Subir la versión en `pyproject.toml` (`version`) y en `src/deepzide_contable/__init__.py` (`__version__`); el workflow falla si no coinciden con el tag.
2. Anotar los cambios en `CHANGELOG.md`.
3. Commit en `main` con el CI en verde.
4. Crear y subir el tag:

   ```bash
   git tag v1.0.0rc1
   git push origin v1.0.0rc1
   ```

5. El workflow corre las pruebas, construye el paquete y, si el environment `pypi` pide aprobación, espera a que alguien la dé en **Actions**. Después publica en https://pypi.org/project/deepzide-contable/.

Una versión publicada en PyPI no se puede reemplazar: un error se corrige con una versión nueva.
