#!/usr/bin/env python3
"""Download a Sentinel-1 GRD scene from Microsoft Planetary Computer as a minimal .SAFE folder.

No account is needed: the sentinel-1-grd collection is public and the blob
storage token comes from Planetary Computer's anonymous SAS endpoint. The folder
holds what test_custom_s1.py and geocode.py read:

    <ID>.SAFE/manifest.safe
    <ID>.SAFE/measurement/<id>-vv.tiff, ...-vh.tiff         (~0.8 GB each)
    <ID>.SAFE/annotation/<id>-vv.xml, ...-vh.xml            (product annotation)
    <ID>.SAFE/annotation/calibration/calibration-<id>-vv.xml, noise-<id>-vv.xml, ...

Flood paper, plan 1c (Assam, July 2024), ascending relative orbit:
    post-flood  S1A_IW_GRDH_1SDV_20240706T114908_20240706T114933_054640_06A6C6
    dry season  S1A_IW_GRDH_1SDV_20240519T114910_20240519T114935_053940_068E82

Usage:
    python fetch_s1_pc.py S1A_IW_GRDH_1SDV_20240706T114908_20240706T114933_054640_06A6C6 --out data
    python fetch_s1_pc.py <ID> --out data --xml-only        # annotations only, a few MB
    python fetch_s1_pc.py <ID> --out data --remote          # measurements as VRTs that read
                                                            # the cloud files on demand
--remote pairs with test_custom_s1.py --bbox, which reads only the window it needs (tens of
MB instead of 1.4 GB). The VRTs carry a Planetary Computer token that expires after about
an hour: run --remote again for a fresh one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-1-grd/items/"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/{account}/{container}"

# asset key -> path inside the .SAFE folder ({id} = lower-case product id, {p} = pol)
LAYOUT = {
    "safe-manifest": "manifest.safe",
    "schema-product-{p}": "annotation/{id}-{p}.xml",
    "schema-calibration-{p}": "annotation/calibration/calibration-{id}-{p}.xml",
    "schema-noise-{p}": "annotation/calibration/noise-{id}-{p}.xml",
    "{p}": "measurement/{id}-{p}.tiff",
}


def _json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def _token(href: str) -> str:
    # https://<account>.blob.core.windows.net/<container>/...
    host, path = href.split("://", 1)[1].split("/", 1)
    return _json(SAS.format(account=host.split(".")[0], container=path.split("/", 1)[0]))["token"]


def _download(url: str, dest: str, retries: int = 4) -> None:
    if os.path.exists(dest):
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    for k in range(retries):
        try:
            urllib.request.urlretrieve(url, dest + ".part")
            os.replace(dest + ".part", dest)
            return
        except OSError as e:
            if k == retries - 1:
                raise
            print(f"  retry {k + 1} after {e}", flush=True)
            time.sleep(2 ** (k + 1))


def _write_vrt(url: str, dest: str) -> None:
    """A one-band VRT that reads the cloud-optimised GeoTIFF over HTTP range requests."""
    import rasterio
    from xml.sax.saxutils import escape
    with rasterio.open(url) as ds:
        w, h, dt = ds.width, ds.height, ds.dtypes[0]
    gdal_t = {"uint16": "UInt16", "int16": "Int16", "float32": "Float32", "uint8": "Byte"}[dt]
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w") as f:
        f.write(f'<VRTDataset rasterXSize="{w}" rasterYSize="{h}">\n'
                f'  <VRTRasterBand dataType="{gdal_t}" band="1">\n'
                f'    <SimpleSource><SourceFilename relativeToVRT="0">/vsicurl/{escape(url)}'
                f'</SourceFilename><SourceBand>1</SourceBand></SimpleSource>\n'
                f'  </VRTRasterBand>\n</VRTDataset>\n')


def fetch(item_id: str, out_dir: str, xml_only: bool = False, remote: bool = False) -> str:
    item = _json(STAC + item_id)
    safe = os.path.join(out_dir, item_id + ".SAFE")
    pid = item_id.lower()
    token = None
    for pol in ("vv", "vh"):
        for key_t, rel_t in LAYOUT.items():
            if xml_only and key_t == "{p}":
                continue
            key = key_t.format(p=pol)
            if key not in item["assets"]:
                continue
            href = item["assets"][key]["href"]
            if key_t == "schema-product-{p}" and "/annotation/rfi/rfi-" in href:
                # Planetary Computer points "schema-product" at the RFI report for newer
                # products; the product annotation (geolocation grid) sits one folder up
                href = href.replace("/annotation/rfi/rfi-", "/annotation/")
            token = token or _token(href)
            dest = os.path.join(safe, rel_t.format(id=pid, p=pol))
            if remote and key_t == "{p}":
                dest = dest[:-len(".tiff")] + ".vrt"
                print(f"  {key:22s} -> {os.path.relpath(dest, out_dir)} (remote)", flush=True)
                _write_vrt(f"{href}?{token}", dest)
                continue
            print(f"  {key:22s} -> {os.path.relpath(dest, out_dir)}", flush=True)
            _download(f"{href}?{token}", dest)
    return safe


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("item_ids", nargs="+")
    ap.add_argument("--out", default="data")
    ap.add_argument("--xml-only", action="store_true", help="skip the two measurement TIFFs")
    ap.add_argument("--remote", action="store_true",
                    help="write VRTs that read the measurement TIFFs from the cloud instead")
    args = ap.parse_args(argv)
    for i in args.item_ids:
        print(f"{i}:", flush=True)
        print("  ->", fetch(i, args.out, args.xml_only, args.remote))


if __name__ == "__main__":
    sys.exit(main())
