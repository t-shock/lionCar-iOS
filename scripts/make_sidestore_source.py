#!/usr/bin/env python3
"""Builds or updates a SideStore / AltStore-compatible source.json for LionCar.

Usage:
    python3 scripts/make_sidestore_source.py \
        --ipa path/to/LionCar-1.0.0.ipa \
        --tag v1.0.0 \
        [--repo owner/repo] \
        [--notes "Release notes"] \
        [--existing old-source.json] \
        [--output source.json]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import plistlib
import re
import subprocess
import sys


def detect_repo(explicit: str | None) -> str:
    if explicit:
        return explicit.strip("/")
    env = os.environ.get("GITHUB_REPOSITORY", "").strip("/")
    if env:
        return env
    try:
        url = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", url)
        if m:
            return m.group(1)
    except Exception:
        pass
    sys.exit("error: pass --repo owner/repo (or set GITHUB_REPOSITORY)")


def read_bundle_id(xtool_path: str) -> str:
    with open(xtool_path, "r", encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^\s*bundleID\s*:\s*(\S+)", line)
            if m:
                return m.group(1).strip("'\"")
    sys.exit(f"error: bundleID not found in {xtool_path}")


def read_plist(path: str) -> dict:
    with open(path, "rb") as f:
        return plistlib.load(f)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def privacy_permissions(info: dict) -> list[dict]:
    keys = [
        ("NSLocationWhenInUseUsageDescription", "LocationWhenInUse"),
        ("NSFaceIDUsageDescription", "FaceID"),
    ]
    out = []
    for plist_key, name in keys:
        desc = info.get(plist_key)
        if desc:
            out.append({"name": name, "usageDescription": desc})
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Generate SideStore/AltStore source.json for LionCar.")
    p.add_argument("--ipa", required=True, help="Path to the built .ipa file")
    p.add_argument("--tag", required=True, help="GitHub release tag hosting the .ipa (e.g. v1.0.0)")
    p.add_argument("--repo", help="GitHub repository in owner/name form (defaults to GITHUB_REPOSITORY or git origin)")
    p.add_argument("--feed-tag", default="sidestore", help="Rolling GitHub release tag hosting source.json (default: sidestore)")
    p.add_argument("--version", help="App marketing version (defaults to CFBundleShortVersionString in Info.plist)")
    p.add_argument("--build", help="App build number (defaults to CFBundleVersion in Info.plist)")
    p.add_argument("--min-os", default="17.0", help="Minimum iOS version (default: 17.0)")
    p.add_argument("--notes", default="", help="Release notes for this version")
    p.add_argument("--existing", help="Optional path to an existing source.json whose older versions will be kept")
    p.add_argument("--output", default="source.json", help="Output path (default: source.json)")
    p.add_argument("--max-versions", type=int, default=15, help="Max versions to keep in the feed (default: 15)")
    args = p.parse_args()

    if not os.path.isfile(args.ipa):
        sys.exit(f"error: IPA not found at {args.ipa}")

    repo = detect_repo(args.repo)
    owner = repo.split("/")[0]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bundle_id = read_bundle_id(os.path.join(root, "xtool.yml"))
    info = read_plist(os.path.join(root, "Info.plist"))

    app_name = info.get("CFBundleDisplayName", "LionCar")
    version = args.version or str(info.get("CFBundleShortVersionString") or args.tag.lstrip("v"))
    build_version = str(args.build or info.get("CFBundleVersion") or "1")
    ipa_filename = os.path.basename(args.ipa)
    ipa_size = os.path.getsize(args.ipa)
    ipa_sha256 = sha256_file(args.ipa)
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    download_url = f"https://github.com/{repo}/releases/download/{args.tag}/{ipa_filename}"
    source_url = f"https://github.com/{repo}/releases/download/{args.feed_tag}/source.json"
    icon_url = f"https://raw.githubusercontent.com/{repo}/main/Resources/AppIcon.png"
    website = f"https://github.com/{repo}"
    notes = args.notes.strip() or f"{app_name} {version}"

    new_entry = {
        "version": version,
        "buildVersion": build_version,
        "date": now_iso,
        "localizedDescription": notes,
        "downloadURL": download_url,
        "size": ipa_size,
        "sha256": ipa_sha256,
        "minOSVersion": args.min_os,
    }

    previous_versions: list[dict] = []
    if args.existing and os.path.isfile(args.existing):
        try:
            with open(args.existing, "r", encoding="utf-8") as f:
                old = json.load(f)
            for app in old.get("apps", []):
                if app.get("bundleIdentifier") == bundle_id:
                    previous_versions = [
                        v for v in app.get("versions", [])
                        if not (v.get("version") == version and str(v.get("buildVersion", "")) == build_version)
                    ]
                    break
        except Exception as e:
            print(f"warning: could not read existing source {args.existing}: {e}", file=sys.stderr)

    versions = ([new_entry] + previous_versions)[: args.max_versions]

    source = {
        "name": app_name,
        "subtitle": "Open-source companion app for connected Stellantis cars",
        "description": (
            "A free, open-source unofficial iPhone app for your connected Peugeot, Citroën, DS, Opel or Vauxhall. "
            "No ads, no analytics, no third-party server."
        ),
        "identifier": f"{bundle_id}.source",
        "sourceURL": source_url,
        "website": website,
        "iconURL": icon_url,
        "tintColor": "#0A7A75",
        "apps": [
            {
                "name": app_name,
                "bundleIdentifier": bundle_id,
                "developerName": owner,
                "subtitle": "Peugeot, Citroën, DS, Opel & Vauxhall",
                "localizedDescription": (
                    "An unofficial, open-source alternative to MyPeugeot, MyCitroën, MyDS, myOpel and MyVauxhall. "
                    "Shows fuel or battery level, range, lock state, odometer, trips, stats, nearby chargers/fuel stations, "
                    "and sends remote commands directly to Stellantis servers."
                ),
                "iconURL": icon_url,
                "tintColor": "#0A7A75",
                "category": "utilities",
                # Legacy top-level fields kept alongside versions[] for older AltStore/SideStore builds
                "version": version,
                "versionDate": now_iso,
                "versionDescription": notes,
                "downloadURL": download_url,
                "size": ipa_size,
                "versions": versions,
                "appPermissions": {
                    "entitlements": [],
                    "privacy": privacy_permissions(info),
                },
            }
        ],
        "news": [],
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(source, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Wrote {args.output} ({app_name} {version} build {build_version}, {ipa_size} bytes, {len(versions)} version(s))")


if __name__ == "__main__":
    main()
