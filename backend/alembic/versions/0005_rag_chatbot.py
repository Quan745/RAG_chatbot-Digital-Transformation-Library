"""Bổ sung bảng cho RAG Chatbot (Ollama): tai_lieu_embedding, ban_mem_chunk, chat_phien, chat_tin_nhan.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-30
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tai_lieu_embedding",
        sa.Column("tai_lieu_id", sa.Integer(), sa.ForeignKey("tai_lieu.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("noi_dung_gom", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("embedding", postgresql.ARRAY(sa.Float()), nullable=False),
        sa.Column("cap_nhat_luc", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    op.create_table(
        "ban_mem_chunk",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tai_lieu_id", sa.Integer(), sa.ForeignKey("tai_lieu.id", ondelete="CASCADE"), nullable=False),
        sa.Column("thu_tu", sa.Integer(), nullable=False),
        sa.Column("so_trang", sa.Integer(), nullable=False),
        sa.Column("noi_dung", sa.Text(), nullable=False),
        sa.Column("muc_truy_cap", sa.String(length=20), server_default="cong_khai", nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("embedding", postgresql.ARRAY(sa.Float()), nullable=False),
        sa.Column("cap_nhat_luc", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("muc_truy_cap IN ('cong_khai', 'noi_bo')", name="ban_mem_chunk_muc_truy_cap_check"),
    )
    op.create_index("idx_ban_mem_chunk_tl", "ban_mem_chunk", ["tai_lieu_id"])

    op.create_table(
        "chat_phien",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("nguoi_dung_id", sa.Integer(), sa.ForeignKey("nguoi_dung.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ma_phien_khach", sa.String(length=64), nullable=True),
        sa.Column("tai_lieu_id", sa.Integer(), sa.ForeignKey("tai_lieu.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tao_luc", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("idx_chat_phien_nd", "chat_phien", ["nguoi_dung_id"])

    op.create_table(
        "chat_tin_nhan",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phien_id", sa.String(length=36), sa.ForeignKey("chat_phien.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vai_tro", sa.String(length=20), nullable=False),
        sa.Column("noi_dung", sa.Text(), nullable=False),
        sa.Column(
            "nguon_trich_dan",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("khong_tim_thay", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("phan_hoi", sa.SmallInteger(), nullable=True),
        sa.Column("tao_luc", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("vai_tro IN ('user', 'assistant')", name="chat_tin_nhan_vai_tro_check"),
        sa.CheckConstraint("phan_hoi IS NULL OR phan_hoi IN (-1, 1)", name="chat_tin_nhan_phan_hoi_check"),
    )
    op.create_index("idx_chat_tin_nhan_phien", "chat_tin_nhan", ["phien_id"])


def downgrade() -> None:
    op.drop_index("idx_chat_tin_nhan_phien", table_name="chat_tin_nhan")
    op.drop_table("chat_tin_nhan")
    op.drop_index("idx_chat_phien_nd", table_name="chat_phien")
    op.drop_table("chat_phien")
    op.drop_index("idx_ban_mem_chunk_tl", table_name="ban_mem_chunk")
    op.drop_table("ban_mem_chunk")
    op.drop_table("tai_lieu_embedding")
