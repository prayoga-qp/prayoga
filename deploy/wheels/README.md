# Local wheels for the image build

Wheels put here are offered to pip next to PyPI when the server image is built (server/Dockerfile,
`pip install --find-links /tmp/wheels`). Use it when a network cannot read a package's PyPI index; pip then
reports "from versions: none" for that package. ray, whose index page lists thousands of files, was the usual one
until WannierBerri moved into prayoga-wb without ray (Nov 2026): nothing in the image installs it now.

The wheels are not in git (.gitignore). Download a wheel into this folder under its own name, then rebuild:

    docker compose -f deploy/docker-compose.local.yml --profile qe build

The folder may stay empty (only this README): pip then takes everything from PyPI.

## All the wheels, downloaded on the host (slow network inside Docker)

When pip inside the build crawls (15 Nov 2026: numpy at 7 kB/s from Docker Desktop's VM while the host downloaded
normally), download every wheel the image needs on the host first, for Linux x86_64 / CPython 3.11, with the image's
constraints, and mark the set complete with an empty file ALL_WHEELS: the build then installs from these wheels only
(PIP_NO_INDEX). Without the marker the wheels are only offered beside PyPI, and pip may still download PyPI's copies
of the same versions (it did on 15 Nov). From the repository root, in an environment with Python 3.11+ (PowerShell;
the same with `/` paths in a shell):

    python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > deploy/wheels/core.txt
    pip download -d deploy/wheels -c server/constraints.txt -r deploy/wheels/core.txt -r server/requirements.txt `
        "setuptools>=64" wheel `
        --only-binary=:all: --python-version 3.11 --implementation cp --abi cp311 `
        --platform manylinux_2_28_x86_64 --platform manylinux_2_27_x86_64 --platform manylinux_2_17_x86_64 `
        --platform manylinux2014_x86_64 --platform linux_x86_64
    # the Kwant stage (NEGF Transport): Cython, and the Kwant / tinyarray source releases (PyPI has no wheels)
    pip download -d deploy/wheels "cython>=3" --only-binary=:all: --python-version 3.11 --implementation cp `
        --abi cp311 --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64
    Invoke-WebRequest https://files.pythonhosted.org/packages/3a/87/9e61a456a1845c18ce0d0d0c873044bf3fa745316848866d5e43300d7557/kwant-1.5.0.tar.gz -OutFile deploy/wheels/kwant-1.5.0.tar.gz
    Invoke-WebRequest https://files.pythonhosted.org/packages/2e/6d/832f83d23029c0f22ad6551b3cd053ab614e014dbda204bc4ee1cf3c6cb5/tinyarray-1.2.5.tar.gz -OutFile deploy/wheels/tinyarray-1.2.5.tar.gz
    New-Item -ItemType File -Force deploy/wheels/ALL_WHEELS      # (shell: touch deploy/wheels/ALL_WHEELS)

About 300 MB: 118 wheels for the main stage (a Windows host adds tzdata: harmless), Cython, and the two source
releases (checked 15 Nov 2026: with them, an offline install on Python 3.11 of the core and server requirements works
and records SKFitter v1.1.1 at commit 2948670; the image built offline in about 2 minutes of pip). setuptools is for building PRAYOGA itself;
SKFitter is a wheel from PyPI like the rest (since 4 Dec 2026; before, it came from GitHub). Delete ALL_WHEELS (or the folder's contents) to go back to PyPI; download again after a
change to pyproject.toml, server/requirements.txt or server/constraints.txt.
