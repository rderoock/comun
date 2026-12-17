# Security

Report security problems privately through GitHub: the Security tab, then "Report a vulnerability". Please don't open a public issue.

[THREAT-MODEL.md](THREAT-MODEL.md) describes what Común protects against and what it doesn't. It has not been audited.

## Checking a release

No release has been published yet; for now the code is only on GitHub. Releases will be signed with an SSH key, with the public key in an `allowed_signers` file in this repository and its fingerprint on the project site. To check one, in the folder you downloaded:

```
scripts/verify-release.sh path/to/release/
```

It checks `SHA256SUMS.sig` against that key, then every file against `SHA256SUMS`. A stick or download that fails either check was changed after it was signed.

## Comprobar una versión

Todavía no se ha publicado ninguna versión; por ahora el código está solo en GitHub. Las versiones se firmarán con una llave SSH, con la llave pública en un archivo `allowed_signers` en este repositorio y su huella en el sitio del proyecto. Para comprobar una, corran `scripts/verify-release.sh carpeta/` sobre lo que bajaron: revisa la firma y luego cada archivo.
