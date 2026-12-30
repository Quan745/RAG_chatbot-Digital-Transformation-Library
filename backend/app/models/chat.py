"""Model cho RAG Chatbot: embedding tư liệu, chunk bản mềm PDF và lịch sử hội thoại."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class TaiLieuEmbedding(Base):
    """Vector embedding metadata của từng tư liệu (dùng cho tìm kiếm ngữ nghĩa)."""

    __tablename__ = "tai_lieu_embedding"

    tai_lieu_id: Mapped[int] = mapped_column(ForeignKey("tai_lieu.id", ondelete="CASCADE"), primary_key=True)
    noi_dung_gom: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(100))
    embedding: Mapped[list[float]] = mapped_column(ARRAY(Float))
    cap_nhat_luc: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BanMemChunk(Base):
    """Đoạn văn bản trích xuất từ PDF bản mềm kèm vector embedding và quyền truy cập."""

    __tablename__ = "ban_mem_chunk"
    __table_args__ = (
        CheckConstraint("muc_truy_cap IN ('cong_khai', 'noi_bo')", name="ban_mem_chunk_muc_truy_cap_check"),
        Index("idx_ban_mem_chunk_tl", "tai_lieu_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tai_lieu_id: Mapped[int] = mapped_column(ForeignKey("tai_lieu.id", ondelete="CASCADE"))
    thu_tu: Mapped[int] = mapped_column(Integer)
    so_trang: Mapped[int] = mapped_column(Integer)
    noi_dung: Mapped[str] = mapped_column(Text)
    muc_truy_cap: Mapped[str] = mapped_column(String(20), default="cong_khai", server_default="cong_khai")
    model: Mapped[str] = mapped_column(String(100))
    embedding: Mapped[list[float]] = mapped_column(ARRAY(Float))
    cap_nhat_luc: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatPhien(Base):
    """Phiên trò chuyện với RAG Chatbot (gắn người dùng hoặc mã phiên khách, và tùy chọn 1 tài liệu cụ thể)."""

    __tablename__ = "chat_phien"
    __table_args__ = (Index("idx_chat_phien_nd", "nguoi_dung_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    nguoi_dung_id: Mapped[int | None] = mapped_column(ForeignKey("nguoi_dung.id", ondelete="SET NULL"))
    ma_phien_khach: Mapped[str | None] = mapped_column(String(64))
    tai_lieu_id: Mapped[int | None] = mapped_column(ForeignKey("tai_lieu.id", ondelete="SET NULL"))
    tao_luc: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tin_nhan: Mapped[list["ChatTinNhan"]] = relationship(
        back_populates="phien", cascade="all, delete-orphan", order_by="ChatTinNhan.id"
    )


class ChatTinNhan(Base):
    """Từng lượt hỏi/đáp trong phiên chat, kèm nguồn trích dẫn và phản hồi hữu ích."""

    __tablename__ = "chat_tin_nhan"
    __table_args__ = (
        CheckConstraint("vai_tro IN ('user', 'assistant')", name="chat_tin_nhan_vai_tro_check"),
        CheckConstraint("phan_hoi IS NULL OR phan_hoi IN (-1, 1)", name="chat_tin_nhan_phan_hoi_check"),
        Index("idx_chat_tin_nhan_phien", "phien_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    phien_id: Mapped[str] = mapped_column(ForeignKey("chat_phien.id", ondelete="CASCADE"))
    vai_tro: Mapped[str] = mapped_column(String(20))
    noi_dung: Mapped[str] = mapped_column(Text)
    nguon_trich_dan: Mapped[list[dict]] = mapped_column(JSONB, server_default="'[]'::jsonb")
    khong_tim_thay: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    phan_hoi: Mapped[int | None] = mapped_column(SmallInteger)
    tao_luc: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    phien: Mapped[ChatPhien] = relationship(back_populates="tin_nhan")
