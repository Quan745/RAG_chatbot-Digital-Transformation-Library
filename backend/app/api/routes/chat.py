"""API RAG Chatbot thư viện (dùng Local Ollama)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import ma_phien_khach, yeu_cau_vai_tro
from app.db.session import get_db
from app.models import ChatPhien, ChatTinNhan, NguoiDung
from app.schemas.yeu_cau import ChatHoiVao, ChatPhanHoiVao
from app.services.ollama_client import kiem_tra_ollama
from app.services.rag import sinh_cau_tra_loi

router = APIRouter(prefix="/chat")


def _la_chu_phien(phien: ChatPhien, nd: NguoiDung | None, ma_phien: str) -> bool:
    if nd is not None and phien.nguoi_dung_id == nd.id:
        return True
    if phien.ma_phien_khach and phien.ma_phien_khach == ma_phien:
        return True
    return False


@router.get("/trang-thai")
def trang_thai_ollama(_=Depends(yeu_cau_vai_tro("*"))):
    """Kiểm tra Ollama server và model hiện tại."""
    return kiem_tra_ollama()


@router.post("/hoi")
def hoi_chatbot(
    vao: ChatHoiVao,
    db: Session = Depends(get_db),
    nd: NguoiDung | None = Depends(yeu_cau_vai_tro("*")),
    ma_phien: str = Depends(ma_phien_khach),
):
    """Nhận câu hỏi của bạn đọc, chạy Hybrid RAG + Ollama và lưu lịch sử hội thoại."""
    cau_hoi = vao.cau_hoi.replace("\0", "").strip()
    if not cau_hoi:
        raise HTTPException(status_code=400, detail="Câu hỏi không được để trống.")

    phien: ChatPhien | None = None
    if vao.phien_id:
        phien = db.get(ChatPhien, vao.phien_id)
        if phien is None or not _la_chu_phien(phien, nd, ma_phien):
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên trò chuyện.")

    if phien is None:
        phien = ChatPhien(
            id=str(uuid.uuid4()),
            nguoi_dung_id=nd.id if nd else None,
            ma_phien_khach=ma_phien,
            tai_lieu_id=vao.tai_lieu_id,
        )
        db.add(phien)
        db.flush()
    elif nd is not None and phien.nguoi_dung_id is None:
        phien.nguoi_dung_id = nd.id

    lich_su = [
        {"vai_tro": m.vai_tro, "noi_dung": m.noi_dung}
        for m in db.query(ChatTinNhan)
        .filter(ChatTinNhan.phien_id == phien.id)
        .order_by(ChatTinNhan.id.asc())
        .all()
    ]

    db.add(ChatTinNhan(phien_id=phien.id, vai_tro="user", noi_dung=cau_hoi))
    db.flush()

    ket_qua = sinh_cau_tra_loi(
        db=db,
        cau_hoi=cau_hoi,
        lich_su=lich_su,
        la_khach=(nd is None),
        tai_lieu_id=vao.tai_lieu_id or phien.tai_lieu_id,
    )

    tin_bot = ChatTinNhan(
        phien_id=phien.id,
        vai_tro="assistant",
        noi_dung=ket_qua["tra_loi"],
        nguon_trich_dan=ket_qua["nguon"],
        khong_tim_thay=ket_qua["khong_tim_thay"],
    )
    db.add(tin_bot)
    db.commit()
    db.refresh(tin_bot)

    return {
        "phien_id": phien.id,
        "tin_nhan_id": tin_bot.id,
        "tra_loi": tin_bot.noi_dung,
        "nguon": tin_bot.nguon_trich_dan,
        "khong_tim_thay": tin_bot.khong_tim_thay,
        "ollama_offline": ket_qua["ollama_offline"],
    }


@router.get("/lich-su/{phien_id}")
def lich_su_chat(
    phien_id: str,
    db: Session = Depends(get_db),
    nd: NguoiDung | None = Depends(yeu_cau_vai_tro("*")),
    ma_phien: str = Depends(ma_phien_khach),
):
    """Lấy lịch sử tin nhắn của một phiên chat."""
    phien = db.get(ChatPhien, phien_id)
    if phien is None or not _la_chu_phien(phien, nd, ma_phien):
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên trò chuyện.")

    tin_nhan = (
        db.query(ChatTinNhan)
        .filter(ChatTinNhan.phien_id == phien.id)
        .order_by(ChatTinNhan.id.asc())
        .all()
    )
    return {
        "phien_id": phien.id,
        "tai_lieu_id": phien.tai_lieu_id,
        "tin_nhan": [
            {
                "id": m.id,
                "vai_tro": m.vai_tro,
                "noi_dung": m.noi_dung,
                "nguon": m.nguon_trich_dan,
                "khong_tim_thay": m.khong_tim_thay,
                "phan_hoi": m.phan_hoi,
            }
            for m in tin_nhan
        ],
    }


@router.post("/phan-hoi")
def phan_hoi_tin_nhan(
    vao: ChatPhanHoiVao,
    db: Session = Depends(get_db),
    nd: NguoiDung | None = Depends(yeu_cau_vai_tro("*")),
    ma_phien: str = Depends(ma_phien_khach),
):
    """Đánh dấu câu trả lời hữu ích (1) hoặc chưa hữu ích (-1)."""
    tin = db.get(ChatTinNhan, vao.tin_nhan_id)
    if tin is None or tin.vai_tro != "assistant":
        raise HTTPException(status_code=404, detail="Không tìm thấy tin nhắn.")
    phien = db.get(ChatPhien, tin.phien_id)
    if phien is None or not _la_chu_phien(phien, nd, ma_phien):
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên trò chuyện.")

    tin.phan_hoi = vao.phan_hoi
    db.commit()
    return {"ok": True, "tin_nhan_id": tin.id, "phan_hoi": tin.phan_hoi}
