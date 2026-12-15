#!/usr/bin/env python3
"""서울 Supabase 저장소로 옮길 조각 묶기 (HS 12-12 22:23 「가능하면 모두 국내서버로」).

  python3 tools/sync_pack.py SRC --out DIR --tag sync-<run_id> --layers tiles transit ... [--source "..."]

SRC/<층>/ 아래 파일(.json .mvt .pbf .tsv)을 tar.gz 조각(chunk-0000.tar.gz …)으로 묶고 manifest.json 을 씀.
조각 하나 = 파일 --max-files 개(기본 1200) 이하 · 풀린 크기 --max-bytes(기본 40 MB) 이하 —
Edge Function thisway-map-sync 가 조각 하나를 한 번에(CPU 2초·메모리 256 MB·150초 안) 올릴 수 있는 크기.
층마다 meta.json 은 맨 마지막 조각들에 넣음(조각이 먼저 올라간 뒤 meta 가 바뀌게).
manifest = {"v":1,"tag","source","layers":{층:{files,bytes}},"chunks":[{name,sha256,bytes,files,raw}]}
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tarfile

TOP = {"tiles", "base", "transit", "exits", "access", "poi", "intercity", "config", "osm"}
EXT = (".json", ".mvt", ".pbf", ".tsv")
SAFE = re.compile(r"^[A-Za-z0-9 _.\-/]+$")


def collect(src, layers):
    files, skipped = [], 0
    for layer in layers:
        if layer not in TOP:
            sys.exit(f"모르는 층: {layer}")
        root = os.path.join(src, layer)
        if not os.path.isdir(root):
            print(f"{layer}: 없음 — 건너뜀")
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if not d.startswith("."))
            for fn in sorted(fns):
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, src).replace(os.sep, "/")
                if fn.startswith(".") or not fn.endswith(EXT) or not SAFE.match(rel) or len(rel) > 200:
                    skipped += 1
                    continue
                files.append((rel, os.path.getsize(full)))
    return files, skipped


def order(files):
    """meta.json(층 바로 아래)은 맨 뒤로"""
    def is_meta(rel):
        p = rel.split("/")
        return len(p) == 2 and p[1] == "meta.json"
    return [f for f in files if not is_meta(f[0])] + [f for f in files if is_meta(f[0])]


def plan(files, max_files, max_bytes):
    chunks, cur, cur_b = [], [], 0
    for rel, size in files:
        if cur and (len(cur) >= max_files or cur_b + size > max_bytes):
            chunks.append(cur)
            cur, cur_b = [], 0
        cur.append((rel, size))
        cur_b += size
    if cur:
        chunks.append(cur)
    return chunks


def write_chunk(src, items, path):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for rel, _ in items:
            ti = tar.gettarinfo(os.path.join(src, rel), arcname=rel)
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            ti.mtime = 0
            ti.mode = 0o644
            with open(os.path.join(src, rel), "rb") as f:
                tar.addfile(ti, f)
    data = gzip.compress(raw.getvalue(), compresslevel=6, mtime=0)
    with open(path, "wb") as f:
        f.write(data)
    return len(data), hashlib.sha256(data).hexdigest(), raw.tell()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--layers", nargs="+", required=True)
    ap.add_argument("--source", default="")
    ap.add_argument("--max-files", type=int, default=1200)
    ap.add_argument("--max-bytes", type=int, default=40 * 1024 * 1024)
    a = ap.parse_args()
    if not re.match(r"^sync-[0-9]{1,15}(-[0-9]{1,3})?$", a.tag):
        sys.exit("tag 모양: sync-<숫자>")
    os.makedirs(a.out, exist_ok=True)
    files, skipped = collect(a.src, a.layers)
    if not files:
        sys.exit("올릴 파일 없음")
    layers = {}
    for rel, size in files:
        L = layers.setdefault(rel.split("/")[0], {"files": 0, "bytes": 0})
        L["files"] += 1
        L["bytes"] += size
    chunks = []
    for i, items in enumerate(plan(order(files), a.max_files, a.max_bytes)):
        name = f"chunk-{i:04d}.tar.gz"
        nbytes, sha, raw = write_chunk(a.src, items, os.path.join(a.out, name))
        chunks.append({"name": name, "sha256": sha, "bytes": nbytes, "files": len(items), "raw": raw})
    man = {"v": 1, "tag": a.tag, "source": a.source[:200], "layers": layers, "chunks": chunks}
    with open(os.path.join(a.out, "manifest.json"), "w") as f:
        json.dump(man, f, ensure_ascii=False, indent=0)
    gz = sum(c["bytes"] for c in chunks)
    desc = ", ".join("%s:%d" % (k, v["files"]) for k, v in layers.items())
    print(f"층 {desc} · 건너뜀 {skipped}")
    print(f"조각 {len(chunks)}개, 압축 {gz / 1e6:.1f} MB, 가장 큰 조각 {max(c['bytes'] for c in chunks) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
