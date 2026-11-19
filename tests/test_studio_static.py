"""The studio server's files from folders of their own (/assets/, /rigged/, /check-runs/): a path that leaves its folder
(.., %2E%2E, an absolute path as %2F... or after a //) is not found; the files in it are served."""
import http.client
from urllib.parse import quote

import catalog_store
from test_motion_create_server import server, studio_server  # noqa: F401  (the fixture: a real server, in this process)


def _status(server, path):  # noqa: F811  (the fixture's name)
    """The answer's status to a GET of the path exactly as written (urllib would not keep every one of them)."""
    host, port = server.base.rsplit("//", 1)[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=60)
    try:
        conn.request("GET", path)
        answer = conn.getresponse()
        answer.read()
        return answer.status
    finally:
        conn.close()


def _escapes(prefix, outside, out_of_folder):
    """Paths under prefix that name `outside` (an absolute path) or `out_of_folder` (relative, from the folder)."""
    bare = str(outside).lstrip("/")
    return [f"{prefix}{out_of_folder}", f"{prefix}{out_of_folder.replace('..', '%2E%2E')}",
            f"{prefix}{out_of_folder.replace('/', '%2F')}", f"{prefix}%2F{quote(bare, safe='')}", f"{prefix}/{bare}",
            f"{prefix}%2Fetc%2Fpasswd", f"{prefix}/etc/passwd", f"{prefix}%00"]


def test_a_path_out_of_its_folder_is_not_found(server, tmp_path, monkeypatch):  # noqa: F811
    outside = tmp_path / "outside.txt"
    outside.write_text("not for the page")
    rigged, runs, kept = tmp_path / "store" / "rigged", tmp_path / "store" / "runs", tmp_path / "store" / "kept"
    (rigged / "hair" / "hair001").mkdir(parents=True)
    (rigged / "hair" / "hair001" / "static.json").write_text("{}")
    (runs / "r1" / "images").mkdir(parents=True)
    (runs / "r1" / "images" / "a.png").write_bytes(b"png")
    (kept / "r0" / "images").mkdir(parents=True)
    (kept / "r0" / "images" / "b.png").write_bytes(b"png")
    monkeypatch.setattr(studio_server.catalog_rig, "RIGGED", rigged)
    monkeypatch.setattr(studio_server.check_all, "RUNS", runs)
    monkeypatch.setattr(studio_server.check_all, "KEPT", kept)

    asset = next(p for p in sorted(catalog_store.assets().rglob("*.svg")))
    served = [f"/assets/{asset.relative_to(catalog_store.assets()).as_posix()}", "/rigged/hair/hair001/static.json",
              "/check-runs/r1/images/a.png", "/check-runs/r0/images/b.png"]  # (the last: a kept run's)
    for path in served:
        assert _status(server, path) == 200, path

    refused = (_escapes("/assets/", outside, "../catalog.json")
               + _escapes("/rigged/", outside, "../../outside.txt")
               + _escapes("/check-runs/", outside, "../../outside.txt"))
    for path in refused:
        assert _status(server, path) == 404, path
