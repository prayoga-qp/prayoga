# Security

## Reporting a vulnerability

Please report security problems privately by e-mail to **support@prayoga-qp.in**, not in a public GitHub issue,
pull request or discussion. Say what is affected (the web platform, a container image, the Python package), the
version, how to reproduce it and what an attacker could do. You will get an acknowledgement within a few working days;
we will tell you what we find, agree on a date before anything is made public, and credit you if you wish.

## Supported versions

Security fixes go into the latest release (the 1.0.x line from v1.0.0) and the hosted server, <https://prayoga-qp.in>.
If you run your own server, update it with `deploy/update.sh` (docs/WEB_PLATFORM.md).

## Scope

The PRAYOGA web platform (server, workers, web app, the deployment files in `deploy/`) and the `prayoga-core` and
`prayoga-wb` packages. Problems in the programs PRAYOGA runs (Quantum ESPRESSO, Wannier90, Kwant, WannierBerri,
SKFitter, Keycloak, ...) are best reported to their projects as well; tell us too if PRAYOGA's use of them is affected.
