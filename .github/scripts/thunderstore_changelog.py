"""
Puts the GitHub release notes into the Thunderstore package as CHANGELOG.md.

Takes the package zip attached to a release (built by build.ps1 -Package), checks that its
manifest version matches the release tag, and writes a copy with a CHANGELOG.md made from the
notes of every published release, newest first.

    python thunderstore_changelog.py <tag> <package.zip> <output.zip>

Environment: GH_REPO (owner/name) and GH_TOKEN, to read the releases; or RELEASES_FILE, a JSON
file in the shape of the GitHub "list releases" API, for testing.
"""
import json
import os
import sys
import urllib.request
import zipfile


def releases():
    if os.environ.get("RELEASES_FILE"):
        with open(os.environ["RELEASES_FILE"], encoding="utf-8") as fh:
            return json.load(fh)
    found, page = [], 1
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{os.environ['GH_REPO']}/releases?per_page=100&page={page}",
            headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}",
                     "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req) as resp:
            batch = json.load(resp)
        found += batch
        if len(batch) < 100:
            return found
        page += 1


def changelog(tag):
    published = [r for r in releases() if not r["draft"] and not r["prerelease"]]
    if not any(r["tag_name"] == tag for r in published):
        sys.exit(f"{tag} is not a published (non-draft, non-prerelease) release")
    published.sort(key=lambda r: r["published_at"], reverse=True)
    lines = ["# Changelog", ""]
    for r in published:
        notes = (r.get("body") or "").replace("\r\n", "\n").strip()
        lines += [f"## {r['tag_name'].lstrip('v')}", "", notes or "No release notes.", ""]
    return "\n".join(lines)


def main():
    tag, src, out = sys.argv[1:4]
    version = tag.lstrip("v")
    with zipfile.ZipFile(src) as z:
        manifest = json.loads(z.read("manifest.json").decode("utf-8-sig"))
        if manifest["version_number"] != version:
            sys.exit(f"package is version {manifest['version_number']}, release tag is {tag}")
        entries = [(info, z.read(info.filename)) for info in z.infolist() if info.filename != "CHANGELOG.md"]
    text = changelog(tag)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in entries:
            z.writestr(info, data)
        z.writestr("CHANGELOG.md", text)
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
