#!/usr/bin/env python3
"""Build trackers.json, the tracker list the Nandi app refuses in its browser.

Usage (from the registry repo):

    python tools/build_trackers.py            # fetch the source list, write trackers.json
    python tools/build_trackers.py --from F   # build from a local copy of the source
    python tools/build_trackers.py --check    # validate trackers.json; fail if it is broken
    python tools/build_trackers.py --sign-command   # print the owner's signing command

The source is Peter Lowe's ad and tracking server list
(https://pgl.yoyo.org/adservers/), used with his permission (2026-11-28). It
includes malicious command-and-control domains from Domain Intelligence
(https://domainintelligence.uk/).

The source is untrusted text: every line must be a plain lowercase host name,
or the build fails and nothing is written. When the domains haven't changed,
trackers.json is left alone. A new list gets today's version and an empty
signature: this tool never signs. The owner signs (see --sign-command) and pastes
the signature in. The app refuses an unsigned or tampered list and keeps the
one it has.

What the signature names (the app's `domain::trackers::digest`): the first 40
hex digits of the SHA-256 of the domains, one per line, each line ending in
"\\n". It goes where a release's commit goes in `nandi sign`.

Stdlib only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACKERS = ROOT / "trackers.json"
SOURCE_URL = (
    "https://pgl.yoyo.org/adservers/serverlist.php"
    "?hostformat=nohtml&showintro=0&mimetype=plaintext"
)
SOURCES = [
    {
        "name": "Peter Lowe's ad and tracking server list",
        "url": "https://pgl.yoyo.org/adservers/",
        "note": "Used with permission (2026-11-28).",
    },
    {
        "name": "Domain Intelligence",
        "url": "https://domainintelligence.uk/",
        "note": "Malicious command-and-control domains.",
    },
]
# Kept in step with the app (domain::trackers): limits and the host rule
MOST_DOMAINS = 100_000
MOST_BYTES = 4 * 1024 * 1024
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
VERSION = re.compile(r"^\d{1,9}(\.\d{1,9}){2,3}$")


def is_plain_host(name: str) -> bool:
    if not name or len(name) > 253:
        return False
    labels = name.split(".")
    return (
        len(labels) >= 2
        and all(LABEL.match(label) for label in labels)
        and not labels[-1].isdigit()
    )


def digest(domains: list[str]) -> str:
    text = "".join(f"{domain}\n" for domain in domains)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:40]


def read_source(text: str) -> list[str]:
    """The source's domains, in order. Any line that isn't a plain host fails."""
    domains: list[str] = []
    bad: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        (domains if is_plain_host(line) else bad).append(line)
    if bad:
        raise ValueError(f"{len(bad)} lines aren't plain host names, e.g. {bad[0][:80]!r}")
    if not domains:
        raise ValueError("the source has no domains")
    if len(domains) > MOST_DOMAINS:
        raise ValueError(f"the source has {len(domains)} domains, more than {MOST_DOMAINS}")
    if len(set(domains)) != len(domains):
        raise ValueError("the source lists a domain twice")
    return domains


def fetch_source() -> str:
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "nandi-registry"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed https URL)
        body = response.read(MOST_BYTES + 1)
    if len(body) > MOST_BYTES:
        raise ValueError(f"the source is over {MOST_BYTES} bytes")
    return body.decode("ascii")


def today_version(today: dt.date) -> str:
    return f"{today.year}.{today.month}.{today.day}"


def next_version(today: dt.date, current: str | None) -> str:
    """Today's date, or today's with a fourth number when today's is taken:
    the app takes only a list newer than the one it has."""
    version = today_version(today)
    if current is None or not current.startswith(version):
        return version
    rest = current[len(version) :]
    taken = int(rest[1:]) if rest.startswith(".") and rest[1:].isdigit() else 0
    return f"{version}.{taken + 1}"


def build(domains: list[str], today: dt.date, current: str | None = None) -> dict:
    return {
        "format": 1,
        "version": next_version(today, current),
        "date": today.isoformat(),
        "sources": SOURCES,
        "digest": digest(domains),
        "signature": "",
        "domains": domains,
    }


def check(data: dict) -> list[str]:
    """What is wrong with a trackers.json, if anything (signature not checked)."""
    problems: list[str] = []
    version = str(data.get("version", ""))
    if not VERSION.match(version):
        problems.append(f"version {version!r} isn't like 2026.11.28")
    domains = data.get("domains")
    if not isinstance(domains, list) or not domains:
        return problems + ["domains must be a non-empty list"]
    if len(domains) > MOST_DOMAINS:
        problems.append(f"{len(domains)} domains, more than {MOST_DOMAINS}")
    bad = [d for d in domains if not isinstance(d, str) or not is_plain_host(d)]
    if bad:
        problems.append(f"{len(bad)} domains aren't plain host names, e.g. {bad[0]!r}")
    elif data.get("digest") != digest(domains):
        problems.append("digest doesn't match the domains")
    return problems


def write(data: dict, path: Path = TRACKERS) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=True) + "\n"
    if len(text.encode()) > MOST_BYTES:
        raise ValueError(f"trackers.json would be over {MOST_BYTES} bytes")
    path.write_bytes(text.encode("ascii"))  # LF on every OS


def sign_command(data: dict) -> str:
    return (
        "nandi sign --kind trackers --id trackers "
        f"--release {data['version']} --commit {data['digest']} --key keyring:publisher"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", help="a local copy of the source list")
    parser.add_argument("--check", action="store_true", help="validate trackers.json")
    parser.add_argument("--sign-command", action="store_true", help="print the signing command")
    args = parser.parse_args(argv)

    current = json.loads(TRACKERS.read_text("utf-8")) if TRACKERS.exists() else None
    if args.check or args.sign_command:
        if current is None:
            print("trackers.json is missing", file=sys.stderr)
            return 1
        problems = check(current)
        for problem in problems:
            print(f"trackers.json: {problem}", file=sys.stderr)
        if problems:
            return 1
        if args.sign_command:
            print(sign_command(current))
        elif not current.get("signature"):
            print("trackers.json is valid but not signed yet")
        return 0

    text = Path(args.source).read_text("ascii") if args.source else fetch_source()
    domains = read_source(text)
    if current is not None and current.get("domains") == domains:
        print("The source list hasn't changed; trackers.json is left alone")
        return 0
    data = build(domains, dt.date.today(), current.get("version") if current else None)
    write(data)
    print(f"Wrote trackers.json {data['version']}: {len(domains)} domains, unsigned")
    print(f"Sign it with: {sign_command(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
