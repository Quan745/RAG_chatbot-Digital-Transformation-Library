"""Kiểm thử đơn vị cho dịch vụ RAG Chatbot (không cần Ollama đang chạy)."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services.ollama_client import OllamaKhongKhaDungError
from app.services.rag import cosine_top_k, ghep_noi_dung_tai_lieu, sinh_cau_tra_loi


def test_ghep_noi_dung_tai_lieu():
    dong = SimpleNamespace(
        tieu_de="Chuyển đổi số trong lưu trữ",
        tac_gia="Nguyễn Văn A",
        gvhd=None,
        loai_hinh="sach",
        nam=2024,
        chu_de_nhan="Lưu trữ số",
        ma_van_de_ten="Lưu trữ",
        ghi_chu="Tái bản lần 2",
    )
    ket_qua = ghep_noi_dung_tai_lieu(dong)
    assert "Tiêu đề: Chuyển đổi số trong lưu trữ" in ket_qua
    assert "Tác giả: Nguyễn Văn A" in ket_qua
    assert "Chủ đề: Lưu trữ số" in ket_qua
    assert "Năm: 2024" in ket_qua


def test_cosine_top_k_xep_hang_dung():
    q = [1.0, 0.0, 0.0]
    ung_vien = [
        (10, [0.0, 1.0, 0.0]),
        (20, [0.9, 0.1, 0.0]),
        (30, [0.5, 0.5, 0.0]),
    ]
    top = cosine_top_k(q, ung_vien, k=2)
    assert [tid for tid, _ in top] == [20, 30]
    assert top[0][1] > top[1][1]


def test_sinh_cau_tra_loi_dung_ollama_va_fallback():
    db = MagicMock()
    nguon_mau = [
        {
            "tai_lieu_id": 1,
            "ky_hieu": "S-001",
            "tieu_de": "Quản trị văn phòng hiện đại",
            "so_ban": 2,
            "so_ban_con": 1,
            "co_ban_mem": True,
            "muc_truy_cap": "cong_khai",
            "so_trang": 12,
        }
    ]

    with patch("app.services.rag.truy_xuat_ngu_canh", return_value=("ngữ cảnh", nguon_mau, [])):
        with patch("app.services.rag.chat_ollama", return_value="Bạn có thể tham khảo [ID:1] ở trang 12."):
            res = sinh_cau_tra_loi(db, "Tìm sách quản trị văn phòng", [], la_khach=True)
            assert res["ollama_offline"] is False
            assert res["khong_tim_thay"] is False
            assert "[ID:1]" in res["tra_loi"]

        with patch("app.services.rag.chat_ollama", side_effect=OllamaKhongKhaDungError("offline")):
            res_fb = sinh_cau_tra_loi(db, "Tìm sách quản trị văn phòng", [], la_khach=True)
            assert res_fb["ollama_offline"] is True
            assert "Quản trị văn phòng hiện đại" in res_fb["tra_loi"]
            assert res_fb["nguon"] == nguon_mau
