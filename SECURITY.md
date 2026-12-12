# Security

Report security problems privately through GitHub: the Security tab, then "Report a vulnerability". Please don't open a public issue.

[THREAT-MODEL.md](THREAT-MODEL.md) describes what Común protects against and what it doesn't. It has not been audited.

## Checking a release

Releases are signed with an SSH key. The public key is in `allowed_signers` at the top of this repository, and its fingerprint is on the project site. In the folder you downloaded:

```
scripts/verify-release.sh path/to/release/
```

It checks `SHA256SUMS.sig` against that key, then every file against `SHA256SUMS`. A stick or download that fails either check was changed after it was signed.

## Comprobar una versión

Las versiones se firman con una llave SSH. La llave pública está en `allowed_signers`, arriba en este repositorio, y su huella está en el sitio del proyecto. Corra `scripts/verify-release.sh carpeta/` sobre lo que bajó: revisa la firma y luego cada archivo.
