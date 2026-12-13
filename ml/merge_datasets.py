"""
ETAPA 1 → 2 — PREPARO DO DATASET COMBINADO: WGISD (Embrapa) + Grapevine Bunch Detection (Zenodo).

    python ml/collect_wgisd.py && python ml/prepare_dataset.py     # ml/datasets/wgisd-cachos
    python ml/collect_gbd.py                                       # ml/datasets/fontes/gbd
    python ml/merge_datasets.py                                    # ml/datasets/gbd-cachos e oasis-cachos-v2

Por que combinar: o WGISD tem fotos de fileiras inteiras do vinhedo, com dezenas de cachos pequenos; as fotos
enviadas pelo painel costumam mostrar um ou poucos cachos, de perto e com o celular. O segundo conjunto cobre
esse enquadramento com fotos reais anotadas.

Passos (registrados em preparo.json):
1. validação das fotos do GBD — decodificação completa, rótulos conferidos (5 campos, classe 0, coordenadas
   normalizadas; caixas na borda recortadas, degeneradas descartadas); foto sem caixa válida é excluída;
2. normalização — RGB 8 bits, JPEG sem EXIF, lado maior limitado (as fotos do GBD já têm 720 px);
3. vazamento — quase-duplicatas (dHash) entre divisões diferentes do GBD são registradas e a cópia que
   estiver no treino ou na validação é removida, para o teste continuar independente;
4. divisões oficiais mantidas nas duas fontes: o teste do WGISD continua comparável com o modelo anterior
   e com a literatura, e o teste do GBD mede o desempenho em fotos de perto;
5. saída: gbd-cachos/ (só o GBD, para avaliação separada) e oasis-cachos-v2/ (as duas fontes, para treino),
   com metadata.csv (fonte, variedade quando conhecida, qualidade) e data.yaml.

Nenhuma imagem é gerada artificialmente; o aumento de dados acontece só durante o treinamento.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from ml.dataset_tools import (  # noqa: E402
    dhash,
    format_yolo_labels,
    hamming,
    image_quality,
    parse_yolo_labels,
    quality_flags,
    resize_max_side,
    write_data_yaml,
)
from ml.sources import GBD_DOI, GBD_LICENSE, WGISD_COMMIT, WGISD_LICENSE  # noqa: E402

SPLITS = ("train", "val", "test")
DATASETS = ROOT / "ml" / "datasets"
GBD_VARIETY = "Não informada (GBD)"
FIELDS = ["id", "fonte", "divisao", "variedade", "cachos_anotados", "largura", "altura", "brilho", "contraste", "nitidez", "alertas", "licenca"]


def prepare_gbd(source: Path, out: Path, max_side: int, quality: int, near_dup_bits: int) -> tuple[list[dict], dict]:
    if out.exists():
        shutil.rmtree(out)
    rows: list[dict] = []
    report = {"excluidas": [], "caixas_recortadas": 0, "linhas_descartadas": 0, "vazamento_removido": []}
    hashes: dict[tuple[str, str], int] = {}
    staged: dict[tuple[str, str], tuple[Image.Image, str, int, dict]] = {}
    for split in SPLITS:
        for img_path in sorted((source / split / "images").glob("IMG_*.jpg")):
            stem = img_path.stem
            try:
                with Image.open(img_path) as im:
                    im.load()
                    img = im.convert("RGB")
            except OSError as exc:
                report["excluidas"].append({"id": stem, "motivo": f"imagem inválida: {exc}"})
                continue
            check = parse_yolo_labels((source / split / "labels" / f"{stem}.txt").read_text())
            report["caixas_recortadas"] += check.clipped
            report["linhas_descartadas"] += check.dropped
            if not check.boxes:
                report["excluidas"].append({"id": stem, "motivo": "nenhuma caixa válida"})
                continue
            img = resize_max_side(img, max_side)
            hashes[(split, stem)] = dhash(img)
            staged[(split, stem)] = (img, format_yolo_labels(check.boxes), len(check.boxes), image_quality(img))

    # vazamento: quase-duplicata do teste (ou da validação) presente numa divisão anterior → sai do treino/validação
    order = {"test": 0, "val": 1, "train": 2}
    keys = sorted(hashes, key=lambda k: (order[k[0]], k[1]))
    removed: set[tuple[str, str]] = set()
    for i, a in enumerate(keys):
        if a in removed:
            continue
        for b in keys[i + 1:]:
            if b[0] != a[0] and b not in removed and hamming(hashes[a], hashes[b]) <= near_dup_bits:
                removed.add(b)
                report["vazamento_removido"].append({"removida": f"{b[0]}/{b[1]}", "parecida_com": f"{a[0]}/{a[1]}"})

    for (split, stem), (img, labels, boxes, q) in staged.items():
        if (split, stem) in removed:
            continue
        image_id = f"gbd_{stem}"
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        img.save(out / "images" / split / f"{image_id}.jpg", "JPEG", quality=quality, optimize=True)
        (out / "labels" / split / f"{image_id}.txt").write_text(labels, encoding="utf-8")
        rows.append({
            "id": image_id, "fonte": "GBD", "divisao": split, "variedade": GBD_VARIETY, "cachos_anotados": boxes,
            "largura": img.width, "altura": img.height, "brilho": round(q["brightness"], 1), "contraste": round(q["contrast"], 1),
            "nitidez": round(q["sharpness"], 1), "alertas": ";".join(quality_flags(q)), "licenca": GBD_LICENSE,
        })
    return rows, report


def wgisd_rows(dataset: Path) -> list[dict]:
    with open(dataset / "metadata.csv", encoding="utf-8") as f:
        meta = {r["id"]: r for r in csv.DictReader(f)}
    rows = []
    for split in SPLITS:
        for img_path in sorted((dataset / "images" / split).glob("*.jpg")):
            m = meta.get(img_path.stem, {})
            boxes = sum(1 for line in (dataset / "labels" / split / f"{img_path.stem}.txt").read_text().splitlines() if line.strip())
            with Image.open(img_path) as im:
                width, height = im.size
            rows.append({
                "id": img_path.stem, "fonte": "WGISD", "divisao": split, "variedade": m.get("variedade", ""), "cachos_anotados": boxes,
                "largura": width, "altura": height, "brilho": m.get("brilho", ""), "contraste": m.get("contraste", ""),
                "nitidez": m.get("nitidez", ""), "alertas": m.get("alertas_qualidade", ""), "licenca": WGISD_LICENSE,
            })
    return rows


def write_metadata(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (SPLITS.index(r["divisao"]), r["id"])))


def summary(rows: list[dict]) -> dict:
    out: dict[str, dict] = {}
    for split in SPLITS:
        part = [r for r in rows if r["divisao"] == split]
        out[split] = {
            "imagens": len(part),
            "cachos": sum(int(r["cachos_anotados"]) for r in part),
            "por_fonte": dict(Counter(r["fonte"] for r in part)),
        }
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Dataset combinado WGISD + Grapevine Bunch Detection")
    p.add_argument("--wgisd", type=Path, default=DATASETS / "wgisd-cachos")
    p.add_argument("--gbd-source", type=Path, default=DATASETS / "fontes" / "gbd")
    p.add_argument("--gbd-out", type=Path, default=DATASETS / "gbd-cachos")
    p.add_argument("--out", type=Path, default=DATASETS / "oasis-cachos-v2")
    p.add_argument("--max-side", type=int, default=1024)
    p.add_argument("--jpeg-quality", type=int, default=92)
    p.add_argument("--near-dup-bits", type=int, default=6)
    p.add_argument("--report-dir", type=Path, default=ROOT / "ml" / "reports" / "oasis-cachos-v2-dados")
    args = p.parse_args()

    if not (args.wgisd / "data.yaml").exists():
        raise SystemExit(f"{args.wgisd} não existe: rode ml/collect_wgisd.py e ml/prepare_dataset.py antes.")
    if not (args.gbd_source / "train" / "images").exists():
        raise SystemExit(f"{args.gbd_source} não existe: rode ml/collect_gbd.py antes.")

    gbd, gbd_report = prepare_gbd(args.gbd_source, args.gbd_out, args.max_side, args.jpeg_quality, args.near_dup_bits)
    write_metadata(args.gbd_out / "metadata.csv", gbd)
    write_data_yaml(args.gbd_out / "data.yaml", args.gbd_out, ["cacho"], [f"Grapevine Bunch Detection ({GBD_DOI}), fotos originais"])

    wgisd = wgisd_rows(args.wgisd)
    if args.out.exists():
        shutil.rmtree(args.out)
    for src_root, rows in ((args.wgisd, wgisd), (args.gbd_out, gbd)):
        for r in rows:
            for kind, ext in (("images", ".jpg"), ("labels", ".txt")):
                dest = args.out / kind / r["divisao"] / f"{r['id']}{ext}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_root / kind / r["divisao"] / f"{r['id']}{ext}", dest)
    rows = wgisd + gbd
    write_metadata(args.out / "metadata.csv", rows)
    write_data_yaml(args.out / "data.yaml", args.out, ["cacho"], [
        "OASIS cachos v2: Embrapa WGISD (divisões do preparo) + Grapevine Bunch Detection (divisões oficiais)",
        f"WGISD {WGISD_COMMIT[:10]} ({WGISD_LICENSE}) · GBD {GBD_DOI} ({GBD_LICENSE})",
    ])

    report = {
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "classes": ["cacho"],
        "fontes": {
            "WGISD": {"commit": WGISD_COMMIT, "licenca": WGISD_LICENSE, "divisoes": summary(wgisd)},
            "GBD": {"doi": GBD_DOI, "licenca": GBD_LICENSE, "divisoes": summary(gbd), **gbd_report},
        },
        "combinado": summary(rows),
        "licenca_resultante": f"{WGISD_LICENSE} (a mais restritiva das fontes)",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (args.out / "preparo.json").write_text(text, encoding="utf-8")
    args.report_dir.mkdir(parents=True, exist_ok=True)
    (args.report_dir / "preparo.json").write_text(text, encoding="utf-8")
    shutil.copy2(args.out / "metadata.csv", args.report_dir / "metadata.csv")
    for split, s in report["combinado"].items():
        print(f"  {split:5s}: {s['imagens']:4d} imagens · {s['cachos']:5d} cachos · {s['por_fonte']}")
    print(f"GBD: excluídas {len(gbd_report['excluidas'])} · caixas recortadas {gbd_report['caixas_recortadas']} · "
          f"linhas descartadas {gbd_report['linhas_descartadas']} · vazamento removido {len(gbd_report['vazamento_removido'])}")


if __name__ == "__main__":
    main()
