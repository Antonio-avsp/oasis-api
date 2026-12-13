"""
ETAPA 1 — COLETA: obtém as fotos originais do Grapevine Bunch Detection Dataset (Zenodo, CC BY 4.0).

    python ml/collect_gbd.py                          # baixa o arquivo oficial (≈670 MB) e confere o MD5
    python ml/collect_gbd.py --zip GrapevineBunchDetection.zip   # usa um arquivo já baixado (também conferido)

Saída: ml/datasets/fontes/gbd/{train,val,test}/{images,labels}/ — só as 910 fotos ORIGINAIS (nome IMG_*),
mantendo as divisões oficiais. As 9.100 cópias de aumento de dados que vêm no mesmo arquivo são ignoradas.
Um manifesto (gbd-manifesto.json) registra DOI, licença, MD5 do arquivo e as contagens.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.sources import (  # noqa: E402
    GBD_AUTHORS,
    GBD_DOI,
    GBD_EXPECTED,
    GBD_LICENSE,
    GBD_LICENSE_URL,
    GBD_MD5,
    GBD_URL,
)

DEFAULT_DEST = ROOT / "ml" / "datasets" / "fontes" / "gbd"
SPLITS = ("train", "val", "test")


def md5_file(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 — conferência de integridade com o MD5 publicado pelo Zenodo, não segurança
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".parcial")
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, read=600)) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def original_members(zf: zipfile.ZipFile) -> dict[str, list[zipfile.ZipInfo]]:
    """Fotos originais (IMG_*.jpg) e rótulos correspondentes, por divisão. Recusa caminhos fora da pasta."""
    out: dict[str, list[zipfile.ZipInfo]] = {s: [] for s in SPLITS}
    for info in zf.infolist():
        path = PurePosixPath(info.filename)
        if info.is_dir() or path.is_absolute() or ".." in path.parts:
            continue
        parts = path.parts
        if len(parts) != 4 or parts[1] not in SPLITS or parts[2] not in {"images", "labels"}:
            continue
        if not parts[3].startswith("IMG_") or path.suffix.lower() not in {".jpg", ".txt"}:
            continue
        out[parts[1]].append(info)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Coleta do Grapevine Bunch Detection Dataset (Zenodo)")
    p.add_argument("--zip", type=Path, help="arquivo já baixado (conferido pelo MD5 publicado)")
    p.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    args = p.parse_args()

    archive = args.zip or (args.dest.parent / "GrapevineBunchDetection.zip")
    if not archive.exists():
        print(f"Baixando {GBD_URL} (≈670 MB)…", flush=True)
        download(GBD_URL, archive)
    digest = md5_file(archive)
    if digest != GBD_MD5:
        raise SystemExit(f"MD5 diferente do publicado no Zenodo: {digest} (esperado {GBD_MD5}).")

    if args.dest.exists():
        shutil.rmtree(args.dest)
    counts: dict[str, dict[str, int]] = {}
    with zipfile.ZipFile(archive) as zf:
        members = original_members(zf)
        for split, infos in members.items():
            for info in infos:
                _, _, kind, name = PurePosixPath(info.filename).parts
                target = args.dest / split / kind / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            images = sorted((args.dest / split / "images").glob("IMG_*.jpg"))
            labels = {q.stem for q in (args.dest / split / "labels").glob("IMG_*.txt")}
            missing = [i.name for i in images if i.stem not in labels]
            if missing:
                raise SystemExit(f"{split}: {len(missing)} fotos sem rótulo (ex.: {missing[:3]}).")
            counts[split] = {"imagens": len(images), "rotulos": len(labels)}

    found = {s: counts[s]["imagens"] for s in SPLITS}
    if found != GBD_EXPECTED:
        raise SystemExit(f"Contagem diferente da esperada: {found} (esperado {GBD_EXPECTED}).")
    manifest = {
        "coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "doi": GBD_DOI,
        "url": GBD_URL,
        "md5": digest,
        "licenca": GBD_LICENSE,
        "licenca_url": GBD_LICENSE_URL,
        "autoria": GBD_AUTHORS,
        "observacao": "Somente as fotos originais (IMG_*); as cópias de aumento de dados do arquivo foram ignoradas.",
        "divisoes": counts,
    }
    (args.dest.parent / "gbd-manifesto.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{sum(found.values())} fotos originais em {args.dest} · {found}")


if __name__ == "__main__":
    main()
