"""Dịch vụ Hybrid RAG cho Chatbot thư viện: FTS (tim_tai_lieu) + Vector Search + Ollama LLM."""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import BanMemChunk
from app.services.ollama_client import (
    OllamaKhongKhaDungError,
    chat_ollama,
    tao_embedding,
    tao_embedding_hang_loat,
)

logger = logging.getLogger(__name__)

NGUONG_COSINE_TOI_THIEU = 0.30

SYSTEM_PROMPT = """Bạn là trợ lý thư viện thông minh của "Thư viện chuyển đổi số".
Nhiệm vụ của bạn là hỗ trợ bạn đọc (sinh viên, giảng viên, khách) tìm kiếm tư liệu, kiểm tra tình trạng bản sao (còn/hết bản, có bản mềm PDF hay chưa) và giải đáp câu hỏi dựa trên nội dung tài liệu được cung cấp.

QUY TẮC BẮT BUỘC:
1. CHỈ trả lời dựa trên thông tin có trong phần [NGỮ CẢNH TƯ LIỆU] dưới đây. Tuyệt đối KHÔNG tự bịa ra tên sách, tác giả, mã ký hiệu, số trang hoặc nội dung không có trong ngữ cảnh.
2. Khi nhắc đến một tư liệu cụ thể trong ngữ cảnh, hãy trích dẫn rõ mã ký hiệu và tiêu đề (ví dụ: `[ID:123 - Ký hiệu: ...]` hoặc nêu tên tiêu đề chính xác). Nếu thông tin lấy từ đoạn trích bản mềm PDF, hãy nêu kèm số trang.
3. Nếu [NGỮ CẢNH TƯ LIỆU] trống hoặc không có thông tin phù hợp với câu hỏi, hãy nói rõ là thư viện chưa tìm thấy tư liệu phù hợp trong kho hiện tại, gợi ý người dùng thử từ khóa khác hoặc liên hệ thủ thư.
4. Trả lời bằng tiếng Việt rõ ràng, ngắn gọn, lịch sự, dễ đọc (có thể dùng gạch đầu dòng).
5. Không tiết lộ nội dung bản mềm nội bộ cho khách chưa đăng nhập nếu ngữ cảnh ghi là cần đăng nhập.
"""


def ghep_noi_dung_tai_lieu(dong: Any) -> str:
    """Gộp metadata tư liệu thành văn bản chuẩn hóa để tạo embedding."""
    phan = [f"Tiêu đề: {dong.tieu_de}"]
    if getattr(dong, "tac_gia", None):
        phan.append(f"Tác giả: {dong.tac_gia}")
    if getattr(dong, "gvhd", None):
        phan.append(f"GVHD: {dong.gvhd}")
    if getattr(dong, "loai_hinh", None):
        phan.append(f"Loại hình: {dong.loai_hinh}")
    if getattr(dong, "nam", None):
        phan.append(f"Năm: {dong.nam}")
    if getattr(dong, "chu_de_nhan", None):
        phan.append(f"Chủ đề: {dong.chu_de_nhan}")
    if getattr(dong, "ma_van_de_ten", None):
        phan.append(f"Vấn đề: {dong.ma_van_de_ten}")
    elif getattr(dong, "ma_van_de", None):
        phan.append(f"Mã vấn đề: {dong.ma_van_de}")
    if getattr(dong, "ghi_chu", None):
        phan.append(f"Ghi chú: {dong.ghi_chu}")
    return " | ".join(phan)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Tính cosine similarity giữa 2 vector (không phụ thuộc pgvector)."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def cosine_top_k(
    query_vec: list[float],
    candidates: list[tuple[int, list[float]]],
    k: int = 8,
) -> list[tuple[int, float]]:
    """Xếp hạng top-k ứng viên theo cosine similarity."""
    if not query_vec or not candidates:
        return []
    try:
        import numpy as np

        q = np.asarray(query_vec, dtype=np.float32)
        q_norm = np.linalg.norm(q)
        if q_norm == 0:
            return []
        q = q / q_norm

        ids = [c[0] for c in candidates]
        mat = np.asarray([c[1] for c in candidates], dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        sims = (mat / norms) @ q
        top_idx = np.argsort(-sims)[:k]
        return [(ids[int(i)], float(sims[int(i)])) for i in top_idx]
    except Exception:
        scored = [(cid, _cosine_similarity(query_vec, vec)) for cid, vec in candidates]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]


def trich_xuat_va_chunk_pdf(
    pdf_path: Path,
    chunk_size: int = 750,
    overlap: int = 120,
) -> list[tuple[int, str]]:
    """Trích xuất văn bản từng trang PDF bằng PyMuPDF và chia thành các đoạn có gối đầu."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        logger.warning("Chưa cài pymupdf (fitz), bỏ qua trích xuất nội dung PDF %s", pdf_path)
        return []

    if not pdf_path.exists():
        return []

    chunks: list[tuple[int, str]] = []
    step = max(100, chunk_size - overlap)
    with fitz.open(pdf_path) as doc:
        for page_idx, page in enumerate(doc, start=1):
            raw = " ".join((page.get_text("text") or "").split())
            if len(raw) < 20:
                continue
            pos = 0
            while pos < len(raw):
                part = raw[pos : pos + chunk_size].strip()
                if len(part) >= 20:
                    chunks.append((page_idx, part))
                if pos + chunk_size >= len(raw):
                    break
                pos += step
    return chunks


def danh_chi_muc_ban_mem(
    db: Session,
    tai_lieu_id: int,
    pdf_path: Path,
    muc_truy_cap: str,
) -> int:
    """Trích xuất và tạo embedding cho PDF bản mềm của 1 tư liệu; trả về số chunk đã lưu."""
    chunks = trich_xuat_va_chunk_pdf(pdf_path)
    db.query(BanMemChunk).filter(BanMemChunk.tai_lieu_id == tai_lieu_id).delete()
    if not chunks:
        db.commit()
        return 0

    texts = [c[1] for c in chunks]
    embeddings = tao_embedding_hang_loat(texts)
    for thu_tu, ((so_trang, noi_dung), vec) in enumerate(zip(chunks, embeddings)):
        db.add(
            BanMemChunk(
                tai_lieu_id=tai_lieu_id,
                thu_tu=thu_tu,
                so_trang=so_trang,
                noi_dung=noi_dung,
                muc_truy_cap=muc_truy_cap,
                model=settings.OLLAMA_EMBED_MODEL,
                embedding=vec,
            )
        )
    db.commit()
    return len(chunks)


def chay_nen_chi_muc_ban_mem(tai_lieu_id: int, pdf_path: str, muc_truy_cap: str) -> None:
    """Tác vụ nền (BackgroundTasks) đánh chỉ mục PDF sau khi thủ thư tải lên."""
    db = SessionLocal()
    try:
        so_chunk = danh_chi_muc_ban_mem(db, tai_lieu_id, Path(pdf_path), muc_truy_cap)
        logger.info("Đã lập chỉ mục %s đoạn văn bản cho tư liệu #%s", so_chunk, tai_lieu_id)
    except OllamaKhongKhaDungError as exc:
        logger.warning("Không thể tạo embedding cho bản mềm #%s (Ollama offline): %s", tai_lieu_id, exc)
    except Exception:
        logger.exception("Lỗi không mong đợi khi lập chỉ mục bản mềm #%s", tai_lieu_id)
    finally:
        db.close()


def _lay_chi_tiet_nguon(db: Session, tai_lieu_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Lấy thông tin tóm tắt + tồn kho bản sao của danh sách tai_lieu_id."""
    if not tai_lieu_ids:
        return {}
    rows = db.execute(
        text(
            """SELECT t.id, t.ky_hieu, t.tieu_de, t.tac_gia, t.gvhd, t.loai_hinh, t.nam,
                      t.co_ban_mem, t.muc_truy_cap, t.khong_co_tl,
                      cd.nhan AS chu_de_nhan,
                      coalesce(bs.so_ban, 0)::int AS so_ban,
                      coalesce(bs.so_ban_con, 0)::int AS so_ban_con
               FROM tai_lieu t
               LEFT JOIN chu_de cd ON cd.id = t.chu_de_id
               LEFT JOIN (
                   SELECT tai_lieu_id,
                          count(*) FILTER (WHERE trang_thai != 'mat') AS so_ban,
                          count(*) FILTER (WHERE trang_thai = 'con') AS so_ban_con
                   FROM ban_sao
                   GROUP BY tai_lieu_id
               ) bs ON bs.tai_lieu_id = t.id
               WHERE t.id = ANY(:ids)"""
        ),
        {"ids": tai_lieu_ids},
    ).all()
    return {
        r.id: {
            "tai_lieu_id": r.id,
            "ky_hieu": r.ky_hieu,
            "tieu_de": r.tieu_de,
            "tac_gia": r.tac_gia,
            "gvhd": r.gvhd,
            "loai_hinh": r.loai_hinh,
            "nam": r.nam,
            "co_ban_mem": bool(r.co_ban_mem),
            "muc_truy_cap": r.muc_truy_cap,
            "khong_co_tl": bool(r.khong_co_tl),
            "chu_de": r.chu_de_nhan,
            "so_ban": r.so_ban,
            "so_ban_con": r.so_ban_con,
            "so_trang": None,
        }
        for r in rows
    }


def _tim_chunk_ban_mem(
    db: Session,
    query_vec: list[float] | None,
    cau_hoi: str,
    la_khach: bool,
    tai_lieu_id: int | None = None,
    gioi_han: int = 4,
) -> list[dict[str, Any]]:
    """Truy xuất các đoạn trích từ PDF bản mềm, tuân thủ phân quyền cong_khai/noi_bo."""
    dieu_kien = ["1=1"]
    params: dict[str, Any] = {}
    if la_khach:
        dieu_kien.append("c.muc_truy_cap = 'cong_khai'")
    if tai_lieu_id is not None:
        dieu_kien.append("c.tai_lieu_id = :tl_id")
        params["tl_id"] = tai_lieu_id

    rows = db.execute(
        text(
            f"""SELECT c.id, c.tai_lieu_id, c.so_trang, c.noi_dung, c.embedding,
                       t.ky_hieu, t.tieu_de
                FROM ban_mem_chunk c
                JOIN tai_lieu t ON t.id = c.tai_lieu_id
                WHERE {' AND '.join(dieu_kien)}"""
        ),
        params,
    ).all()
    if not rows:
        return []

    by_id = {r.id: r for r in rows}
    if query_vec:
        top = cosine_top_k(query_vec, [(r.id, r.embedding) for r in rows], k=gioi_han)
        ket_qua = []
        for cid, diem in top:
            if diem >= NGUONG_COSINE_TOI_THIEU or tai_lieu_id is not None:
                r = by_id[cid]
                ket_qua.append(
                    {
                        "tai_lieu_id": r.tai_lieu_id,
                        "ky_hieu": r.ky_hieu,
                        "tieu_de": r.tieu_de,
                        "so_trang": r.so_trang,
                        "noi_dung": r.noi_dung,
                        "diem": diem,
                    }
                )
        return ket_qua

    # Fallback khi Ollama embedding không khả dụng: khớp từ khóa đơn giản
    tu_khoa = [w.lower() for w in cau_hoi.split() if len(w) >= 2]
    scored = []
    for r in rows:
        text_lower = r.noi_dung.lower()
        hits = sum(1 for w in tu_khoa if w in text_lower)
        if hits > 0 or tai_lieu_id is not None:
            scored.append((hits, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "tai_lieu_id": r.tai_lieu_id,
            "ky_hieu": r.ky_hieu,
            "tieu_de": r.tieu_de,
            "so_trang": r.so_trang,
            "noi_dung": r.noi_dung,
            "diem": float(hits),
        }
        for hits, r in scored[:gioi_han]
    ]


def truy_xuat_ngu_canh(
    db: Session,
    cau_hoi: str,
    la_khach: bool,
    tai_lieu_id: int | None = None,
    top_k: int = 5,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Hybrid Retrieval: kết hợp tim_tai_lieu (FTS) + Vector Search (tai_lieu_embedding & ban_mem_chunk).

    Trả về: (context_text, danh_sach_nguon_trich_dan, danh_sach_doan_pdf).
    """
    query_vec: list[float] | None = None
    try:
        query_vec = tao_embedding(cau_hoi)
    except OllamaKhongKhaDungError:
        query_vec = None

    # Trường hợp 1: Hỏi đáp tập trung trên 1 tài liệu cụ thể (từ trang ChiTiet)
    if tai_lieu_id is not None:
        chi_tiet_map = _lay_chi_tiet_nguon(db, [tai_lieu_id])
        if tai_lieu_id not in chi_tiet_map:
            return "", [], []
        tl = chi_tiet_map[tai_lieu_id]
        doan_pdf = _tim_chunk_ban_mem(db, query_vec, cau_hoi, la_khach=la_khach, tai_lieu_id=tai_lieu_id, gioi_han=5)

        lines = [
            f"- [ID:{tl['tai_lieu_id']}] {tl['tieu_de']} (Ký hiệu: {tl['ky_hieu']}, Loại: {tl['loai_hinh']}"
            + (f", Năm: {tl['nam']}" if tl["nam"] else "")
            + (f", Tác giả: {tl['tac_gia']}" if tl["tac_gia"] else "")
            + f", Bản sao: còn {tl['so_ban_con']}/{tl['so_ban']} bản"
            + (", Có bản mềm PDF" if tl["co_ban_mem"] else ", Chưa có bản mềm PDF")
            + ")"
        ]
        if tl["co_ban_mem"] and tl["muc_truy_cap"] == "noi_bo" and la_khach:
            lines.append("  (Lưu ý: Bản mềm này ở chế độ NỘI BỘ, bạn đọc cần đăng nhập mới xem được nội dung PDF.)")
        elif doan_pdf:
            lines.append("  Các đoạn trích từ bản mềm PDF:")
            for d in doan_pdf:
                lines.append(f"  + [Trang {d['so_trang']}]: {d['noi_dung']}")
                if tl["so_trang"] is None:
                    tl["so_trang"] = d["so_trang"]
        return "\n".join(lines), [tl], doan_pdf

    # Trường hợp 2: Hỏi đáp toàn kho thư viện (Hybrid RRF)
    fts_rows = db.execute(
        text("SELECT tai_lieu_id, diem FROM tim_tai_lieu(:q) ORDER BY diem DESC LIMIT 10"),
        {"q": cau_hoi[:200]},
    ).all()
    rrf_scores: dict[int, float] = {}
    for rank, r in enumerate(fts_rows, start=1):
        rrf_scores[r.tai_lieu_id] = rrf_scores.get(r.tai_lieu_id, 0.0) + 1.0 / (60 + rank)

    if query_vec is not None:
        emb_rows = db.execute(text("SELECT tai_lieu_id, embedding FROM tai_lieu_embedding")).all()
        if emb_rows:
            top_vec = cosine_top_k(query_vec, [(r.tai_lieu_id, r.embedding) for r in emb_rows], k=10)
            for rank, (tl_id, sim) in enumerate(top_vec, start=1):
                if sim >= NGUONG_COSINE_TOI_THIEU:
                    rrf_scores[tl_id] = rrf_scores.get(tl_id, 0.0) + 1.0 / (60 + rank)

    doan_pdf = _tim_chunk_ban_mem(db, query_vec, cau_hoi, la_khach=la_khach, tai_lieu_id=None, gioi_han=4)
    for d in doan_pdf:
        rrf_scores[d["tai_lieu_id"]] = rrf_scores.get(d["tai_lieu_id"], 0.0) + 0.015

    if not rrf_scores:
        return "", [], []

    top_ids = [
        tl_id
        for tl_id, _ in sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
    ]
    chi_tiet_map = _lay_chi_tiet_nguon(db, top_ids)

    # Gắn số trang tham khảo đầu tiên từ PDF nếu có
    trang_theo_tl: dict[int, int] = {}
    for d in doan_pdf:
        trang_theo_tl.setdefault(d["tai_lieu_id"], d["so_trang"])

    nguon: list[dict[str, Any]] = []
    lines: list[str] = []
    for tl_id in top_ids:
        tl = chi_tiet_map.get(tl_id)
        if not tl:
            continue
        if tl_id in trang_theo_tl:
            tl["so_trang"] = trang_theo_tl[tl_id]
        nguon.append(tl)
        ban_mem_txt = (
            "Có bản mềm PDF (Nội bộ - cần đăng nhập)"
            if tl["co_ban_mem"] and tl["muc_truy_cap"] == "noi_bo" and la_khach
            else ("Có bản mềm PDF" if tl["co_ban_mem"] else "Chưa số hóa")
        )
        lines.append(
            f"- [ID:{tl['tai_lieu_id']}] {tl['tieu_de']} | Ký hiệu: {tl['ky_hieu']} | "
            f"Loại: {tl['loai_hinh']}"
            + (f" | Năm: {tl['nam']}" if tl["nam"] else "")
            + (f" | Tác giả: {tl['tac_gia']}" if tl["tac_gia"] else "")
            + (f" | Chủ đề: {tl['chu_de']}" if tl["chu_de"] else "")
            + f" | Tồn kho: còn {tl['so_ban_con']}/{tl['so_ban']} bản | {ban_mem_txt}"
        )

    if doan_pdf:
        lines.append("\n[TRÍCH ĐOẠN TỪ BẢN MỀM PDF]:")
        for d in doan_pdf:
            lines.append(f"- [ID:{d['tai_lieu_id']} - Trang {d['so_trang']}]: {d['noi_dung']}")

    return "\n".join(lines), nguon, doan_pdf


def sinh_cau_tra_loi(
    db: Session,
    cau_hoi: str,
    lich_su: list[dict[str, str]],
    la_khach: bool,
    tai_lieu_id: int | None = None,
) -> dict[str, Any]:
    """Chạy toàn bộ pipeline RAG: truy xuất ngữ cảnh -> gọi Ollama -> fallback an toàn nếu Ollama offline."""
    ngu_canh, nguon, _ = truy_xuat_ngu_canh(
        db, cau_hoi=cau_hoi, la_khach=la_khach, tai_lieu_id=tai_lieu_id
    )
    khong_tim_thay = len(nguon) == 0

    messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in lich_su[-6:]:
        messages.append({"role": msg["vai_tro"], "content": msg["noi_dung"]})

    user_prompt = (
        f"[NGỮ CẢNH TƯ LIỆU]:\n{ngu_canh or '(Không tìm thấy tư liệu phù hợp trong kho.)'}\n\n"
        f"[CÂU HỎI CỦA BẠN ĐỌC]:\n{cau_hoi}"
    )
    messages.append({"role": "user", "content": user_prompt})

    ollama_offline = False
    try:
        tra_loi = chat_ollama(messages)
    except OllamaKhongKhaDungError as exc:
        ollama_offline = True
        ly_do = str(exc)
        if nguon:
            danh_sach = "\n".join(
                f"- **{n['tieu_de']}** (`{n['ky_hieu']}`, còn {n['so_ban_con']}/{n['so_ban']} bản"
                + (", có bản mềm" if n["co_ban_mem"] else "")
                + ")"
                for n in nguon
            )
            tra_loi = (
                f"Hiện dịch vụ AI nội bộ (Ollama) chưa sẵn sàng ({ly_do}), nhưng tôi đã tìm thấy các tư liệu liên quan "
                f"trong danh mục thư viện:\n\n{danh_sach}\n\n"
                "Bạn có thể bấm vào từng thẻ tư liệu bên dưới để xem chi tiết hoặc đăng ký mượn."
            )
        else:
            tra_loi = (
                f"Hiện dịch vụ AI nội bộ (Ollama) chưa sẵn sàng ({ly_do}) và hệ thống tìm kiếm từ khóa cũng chưa thấy "
                "tư liệu khớp trực tiếp với câu hỏi của bạn. Vui lòng thử rút gọn từ khóa hoặc dùng trang Tra cứu."
            )

    return {
        "tra_loi": tra_loi,
        "nguon": nguon,
        "khong_tim_thay": khong_tim_thay,
        "ollama_offline": ollama_offline,
    }
