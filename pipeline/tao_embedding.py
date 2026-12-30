"""Sinh vector embedding cho 3.400 tư liệu và các bản mềm PDF bằng Local Ollama.

Chạy độc lập:
    backend/.venv/Scripts/python -m pipeline.tao_embedding
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from sqlalchemy import text

GOC_DU_AN = Path(__file__).resolve().parents[1]
if str(GOC_DU_AN / "backend") not in sys.path:
    sys.path.insert(0, str(GOC_DU_AN / "backend"))

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import TaiLieuEmbedding
from app.services.ollama_client import OllamaKhongKhaDungError, kiem_tra_ollama, tao_embedding_hang_loat
from app.services.rag import danh_chi_muc_ban_mem, ghep_noi_dung_tai_lieu

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pipeline.tao_embedding")

KICH_THUOC_LO = 64


def chay_tao_embedding(bat_buoc_lai: bool = False) -> None:
    trang_thai = kiem_tra_ollama()
    if not trang_thai["kha_dung"]:
        logger.error("Ollama chưa chạy tại %s (%s). Hãy bật Ollama trước.", trang_thai["url"], trang_thai.get("loi"))
        return

    db = SessionLocal()
    try:
        dieu_kien = "" if bat_buoc_lai else "WHERE e.tai_lieu_id IS NULL"
        rows = db.execute(
            text(
                f"""SELECT t.id, t.tieu_de, t.tac_gia, t.gvhd, t.loai_hinh, t.nam,
                           t.ma_van_de, mv.ten AS ma_van_de_ten,
                           cd.nhan AS chu_de_nhan, t.ghi_chu
                    FROM tai_lieu t
                    LEFT JOIN chu_de cd ON cd.id = t.chu_de_id
                    LEFT JOIN ma_van_de mv ON mv.ma = t.ma_van_de
                    LEFT JOIN tai_lieu_embedding e ON e.tai_lieu_id = t.id
                    {dieu_kien}
                    ORDER BY t.id"""
            )
        ).all()

        logger.info("Cần tạo embedding cho %d tư liệu (model: %s)...", len(rows), settings.OLLAMA_EMBED_MODEL)
        for i in range(0, len(rows), KICH_THUOC_LO):
            lo = rows[i : i + KICH_THUOC_LO]
            van_ban_lo = [ghep_noi_dung_tai_lieu(r) for r in lo]
            vectors = tao_embedding_hang_loat(van_ban_lo)
            for dong, noi_dung_gom, vec in zip(lo, van_ban_lo, vectors):
                hien_co = db.get(TaiLieuEmbedding, dong.id)
                if hien_co:
                    hien_co.noi_dung_gom = noi_dung_gom
                    hien_co.model = settings.OLLAMA_EMBED_MODEL
                    hien_co.embedding = vec
                else:
                    db.add(
                        TaiLieuEmbedding(
                            tai_lieu_id=dong.id,
                            noi_dung_gom=noi_dung_gom,
                            model=settings.OLLAMA_EMBED_MODEL,
                            embedding=vec,
                        )
                    )
            db.commit()
            logger.info("Đã xong %d / %d tư liệu", min(i + KICH_THUOC_LO, len(rows)), len(rows))

        # Lập chỉ mục các bản mềm PDF đã số hóa
        ban_mem_rows = db.execute(
            text(
                """SELECT id, duong_dan_ban_mem, coalesce(muc_truy_cap, 'cong_khai') AS muc_truy_cap
                   FROM tai_lieu
                   WHERE co_ban_mem = true AND duong_dan_ban_mem IS NOT NULL"""
            )
        ).all()
        for r in ban_mem_rows:
            pdf_path = settings.thu_muc_ban_mem / r.duong_dan_ban_mem
            so_chunk = danh_chi_muc_ban_mem(db, r.id, pdf_path, r.muc_truy_cap)
            logger.info("Bản mềm #%d (%s): %d đoạn", r.id, r.duong_dan_ban_mem, so_chunk)

    except OllamaKhongKhaDungError as exc:
        logger.error("Lỗi khi gọi Ollama: %s", exc)
    finally:
        db.close()


if __name__ == "__main__":
    chay_tao_embedding(bat_buoc_lai="--lai" in sys.argv)
