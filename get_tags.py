from functools import cmp_to_key
import gzip
import os
import re
import sys

import requests

DOCKER_HUB_TAGS_URL = "https://hub.docker.com/v2/repositories/library/postgres/tags"
PGDG_PACKAGES_URL = (
    "https://apt.postgresql.org/pub/repos/apt/dists/"
    "{distro}-pgdg/main/binary-{arch}/Packages.gz"
)
REQUEST_TIMEOUT = 30
ARCHITECTURES = ("amd64", "arm64")


def _deb_char_order(ch):
    """Return Debian Policy sort rank for a single non-digit character."""
    if ch == "~":
        return -1
    if ch.isalpha():
        return ord(ch)
    return ord(ch) + 256


def _compare_deb_fragment(a, b):
    """Compare two Debian upstream or revision strings."""
    i = 0
    j = 0
    la = len(a)
    lb = len(b)

    while i < la or j < lb:
        # Compare non-digit prefix
        while (i < la and not a[i].isdigit()) or (j < lb and not b[j].isdigit()):
            ca = _deb_char_order(a[i]) if i < la and not a[i].isdigit() else 0
            cb = _deb_char_order(b[j]) if j < lb and not b[j].isdigit() else 0
            if ca != cb:
                return -1 if ca < cb else 1
            if i < la and not a[i].isdigit():
                i += 1
            if j < lb and not b[j].isdigit():
                j += 1

        # Compare numeric portion
        ni = i
        while ni < la and a[ni].isdigit():
            ni += 1
        nj = j
        while nj < lb and b[nj].isdigit():
            nj += 1

        va = int(a[i:ni]) if ni > i else 0
        vb = int(b[j:nj]) if nj > j else 0
        if va != vb:
            return -1 if va < vb else 1
        i = ni
        j = nj

    return 0


def _split_deb_version(ver):
    """Split a Debian version string into (epoch, upstream, revision)."""
    epoch = 0
    rest = ver
    if ":" in rest:
        epoch_str, rest = rest.split(":", 1)
        epoch = int(epoch_str)
    if "-" in rest:
        upstream, revision = rest.rsplit("-", 1)
    else:
        upstream, revision = rest, ""
    return epoch, upstream, revision


def _compare_deb_versions(a, b):
    """Compare two Debian package version strings like dpkg --compare-versions."""
    ea, ua, ra = _split_deb_version(a)
    eb, ub, rb = _split_deb_version(b)
    if ea != eb:
        return -1 if ea < eb else 1
    cmp_up = _compare_deb_fragment(ua, ub)
    if cmp_up != 0:
        return cmp_up
    return _compare_deb_fragment(ra, rb)


def get_postgres_info(pg_major, distro):
    """Fetch the upstream postgres:<major>-<distro> digest and minor version."""
    target_tag = f"{pg_major}-{distro}"
    resp = requests.get(
        f"{DOCKER_HUB_TAGS_URL}/{target_tag}",
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    target_digest = resp.json().get("digest")
    if not target_digest:
        raise ValueError(f"Digest not found for library/postgres:{target_tag}")

    url = f"{DOCKER_HUB_TAGS_URL}/"
    params = {"name": f"{pg_major}.", "page_size": 100}
    minor_versions = []
    minor_distro_pattern = re.compile(
        rf"^({re.escape(pg_major)}\.\d+)-{re.escape(distro)}$"
    )
    minor_plain_pattern = re.compile(rf"^({re.escape(pg_major)}\.\d+)$")
    plain_candidates = []

    while url:
        page_resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        page_resp.raise_for_status()
        data = page_resp.json()
        for tag in data.get("results", []):
            if tag.get("digest") != target_digest:
                continue
            name = tag.get("name", "")
            match = minor_distro_pattern.fullmatch(name)
            if match:
                minor_versions.append(match.group(1))
                continue
            plain_match = minor_plain_pattern.fullmatch(name)
            if plain_match:
                plain_candidates.append(plain_match.group(1))
        url = data.get("next")
        params = None  # `next` URL already includes query parameters

    candidates = minor_versions or plain_candidates
    if not candidates:
        raise ValueError(
            f"Could not find minor version tag matching {target_tag} ({target_digest})"
        )

    pg_minor = max(
        candidates,
        key=lambda v: [int(part) for part in v.split(".")],
    )
    return target_digest, pg_minor


def get_pgdg_package_versions(package_name, distro, arch):
    """Fetch all available versions of a package from the PGDG APT index."""
    url = PGDG_PACKAGES_URL.format(distro=distro, arch=arch)
    resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()

    packages_text = gzip.decompress(resp.content).decode("utf-8", errors="replace")
    versions = set()
    for stanza in packages_text.split("\n\n"):
        pkg = None
        ver = None
        for line in stanza.splitlines():
            if line.startswith("Package: "):
                pkg = line[len("Package: "):].strip()
            elif line.startswith("Version: "):
                ver = line[len("Version: "):].strip()
        if pkg == package_name and ver:
            versions.add(ver)

    if not versions:
        raise ValueError(
            f"Package {package_name} not found in PGDG {distro}-pgdg ({arch})"
        )
    return versions


def get_partman_info(pg_major, distro):
    """Find the latest pg_partman version available across all target architectures."""
    package_name = f"postgresql-{pg_major}-partman"
    arch_versions = [
        get_pgdg_package_versions(package_name, distro, arch)
        for arch in ARCHITECTURES
    ]
    common_versions = set.intersection(*arch_versions)
    if not common_versions:
        raise ValueError(
            f"No common {package_name} version available across {ARCHITECTURES}"
        )

    partman_pkg_version = max(common_versions, key=cmp_to_key(_compare_deb_versions))
    _, upstream_version, _ = _split_deb_version(partman_pkg_version)
    if not re.fullmatch(r"\d+(?:\.\d+)+", upstream_version):
        raise ValueError(
            f"Unexpected upstream pg_partman version '{upstream_version}' "
            f"from package '{partman_pkg_version}'"
        )
    return upstream_version, partman_pkg_version


def build_tags(pg_major, pg_minor, partman_version, distro):
    """Build the ordered, deduplicated list of image tags."""
    partman_parts = partman_version.split(".")
    partman_prefixes = [
        ".".join(partman_parts[:i]) for i in range(len(partman_parts), 0, -1)
    ]

    raw_tags = []
    for pg_ver in (pg_minor, pg_major):
        for pm_ver in partman_prefixes:
            raw_tags.append(f"{pg_ver}-{pm_ver}-{distro}")
    raw_tags.append(f"{pg_major}-{distro}")
    raw_tags.append("latest")

    return list(dict.fromkeys(raw_tags))


def set_github_output():
    """Detect upstream versions, format Docker tags, and write GitHub Actions outputs."""
    pg_major = os.environ.get("POSTGRESQL_VERSION", "18").strip()
    distro = os.environ.get("DEBIAN_CODENAME", "trixie").strip()
    image_name = os.environ.get("DOCKER_IMAGE_NAME", "sum1re/pgpartman").strip()

    try:
        pg_digest, pg_minor = get_postgres_info(pg_major, distro)
        partman_version, partman_pkg_version = get_partman_info(pg_major, distro)
    except (requests.RequestException, ValueError) as exc:
        print(f"::error::{exc}")
        return 1

    raw_tags = build_tags(pg_major, pg_minor, partman_version, distro)
    formatted_tags = ",".join(f"{image_name}:{tag}" for tag in raw_tags)
    current_digest = f"{pg_digest}@{partman_pkg_version}"

    outputs = {
        "formatted_tags": formatted_tags,
        "postgresql_version": pg_major,
        "pg_minor_version": pg_minor,
        "partman_version": partman_version,
        "partman_pkg_version": partman_pkg_version,
        "raw_tags_string": ",".join(raw_tags),
        "current_digest": current_digest,
    }

    output_file = os.environ.get("GITHUB_OUTPUT")
    if output_file:
        with open(output_file, "a", encoding="utf-8") as f:
            for key, value in outputs.items():
                f.write(f"{key}={value}\n")

    print(f"PostgreSQL: {pg_minor} (major: {pg_major}, digest: {pg_digest})")
    print(f"pg_partman: {partman_version} (pkg: {partman_pkg_version})")
    print(f"Detected tags: {formatted_tags}")
    return 0


if __name__ == "__main__":
    sys.exit(set_github_output())
