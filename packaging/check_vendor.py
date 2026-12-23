"""Checks the vendored packages and collects their licenses.

    python3 check_vendor.py VENDOR_DIR LICENSE_DIR

Fails if a package needs something that is missing or too old, or has no
license text to ship.
"""
import pathlib
import sys
from importlib import metadata

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

vendor, licenses = map(pathlib.Path, sys.argv[1:])
sys.path.insert(0, str(vendor))
problems = []


def check(dist, seen):
    """Everything this package needs, wherever it comes from."""
    if canonicalize_name(dist.name) in seen:
        return
    seen.add(canonicalize_name(dist.name))
    for need in map(Requirement, dist.requires or []):
        if need.marker and not need.marker.evaluate({"extra": ""}):
            continue
        try:
            found = metadata.distribution(need.name)
        except metadata.PackageNotFoundError:
            problems.append(f"{dist.name} needs {need}, which is not installed")
            continue
        if not need.specifier.contains(found.version, prereleases=True):
            problems.append(f"{dist.name} needs {need}, found {found.version}")
        check(found, seen)


seen = set()
listing = ["AeRemote ships these Python packages in /usr/lib/aeremote/vendor.",
           "Their license texts are in the folders beside this file.", ""]
for dist in sorted(metadata.distributions(path=[str(vendor)]), key=lambda d: d.name.lower()):
    check(dist, seen)
    texts = [f for f in dist.files if ".dist-info" in f.parts[0]
             and f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS"))]
    if not texts:
        problems.append(f"{dist.name} has no license text")
    folder = licenses / dist.name
    folder.mkdir(parents=True, exist_ok=True)
    for text in texts:
        (folder / text.name).write_bytes(text.locate().read_bytes())
    about = dist.metadata
    terms = (about.get("License-Expression") or (about.get("License") or "").partition("\n")[0]
             or "see its license text")
    listing.append(f"{dist.name} {dist.version}: {terms}. https://pypi.org/project/{dist.name}/{dist.version}/")
(licenses / "THIRD-PARTY.txt").write_text("\n".join(listing) + "\n")
print("\n".join(listing[3:]))
if problems:
    sys.exit("\n".join(problems))
