"""Client giao tiếp với Local Ollama REST API (embedding + chat)."""
from __future__ import annotations

import httpx

from app.core.config import settings


class OllamaKhongKhaDungError(RuntimeError):
    """Không kết nối được Ollama hoặc model chưa được kéo về."""


def _base_url() -> str:
    return settings.OLLAMA_BASE_URL.rstrip("/")


def kiem_tra_ollama() -> dict:
    """Kiểm tra trạng thái Ollama server và danh sách model hiện có."""
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(f"{_base_url()}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            return {
                "kha_dung": True,
                "url": _base_url(),
                "chat_model": settings.OLLAMA_CHAT_MODEL,
                "embed_model": settings.OLLAMA_EMBED_MODEL,
                "models": models,
            }
    except Exception as exc:
        return {
            "kha_dung": False,
            "url": _base_url(),
            "chat_model": settings.OLLAMA_CHAT_MODEL,
            "embed_model": settings.OLLAMA_EMBED_MODEL,
            "models": [],
            "loi": str(exc),
        }


def tao_embedding_hang_loat(ds_van_ban: list[str], model: str | None = None) -> list[list[float]]:
    """Tạo vector embedding cho danh sách văn bản qua Ollama `/api/embed` (fallback `/api/embeddings`)."""
    if not ds_van_ban:
        return []
    ten_model = model or settings.OLLAMA_EMBED_MODEL
    url = _base_url()
    try:
        with httpx.Client(timeout=settings.OLLAMA_TIMEOUT_SECONDS) as client:
            resp = client.post(f"{url}/api/embed", json={"model": ten_model, "input": ds_van_ban})
            if resp.status_code == 404:
                # Phiên bản Ollama cũ chỉ có /api/embeddings cho từng văn bản
                ket_qua: list[list[float]] = []
                for vb in ds_van_ban:
                    r_cu = client.post(f"{url}/api/embeddings", json={"model": ten_model, "prompt": vb})
                    r_cu.raise_for_status()
                    ket_qua.append(r_cu.json()["embedding"])
                return ket_qua
            resp.raise_for_status()
            data = resp.json()
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(ds_van_ban):
                raise OllamaKhongKhaDungError("Phản hồi embedding từ Ollama không hợp lệ.")
            return embeddings
    except OllamaKhongKhaDungError:
        raise
    except httpx.HTTPError as exc:
        raise OllamaKhongKhaDungError(f"Không thể gọi Ollama embedding ({ten_model}): {exc}") from exc


def tao_embedding(van_ban: str, model: str | None = None) -> list[float]:
    """Tạo vector embedding cho 1 đoạn văn bản."""
    return tao_embedding_hang_loat([van_ban], model=model)[0]


def chat_ollama(messages: list[dict[str, str]], model: str | None = None) -> str:
    """Gọi Ollama `/api/chat` (non-streaming) và trả về nội dung trả lời."""
    ten_model = model or settings.OLLAMA_CHAT_MODEL
    url = _base_url()
    try:
        with httpx.Client(timeout=settings.OLLAMA_TIMEOUT_SECONDS) as client:
            resp = client.post(
                f"{url}/api/chat",
                json={
                    "model": ten_model,
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
            )
            resp.raise_for_status()
            data = resp.json()
            noi_dung = (data.get("message") or {}).get("content", "").strip()
            if not noi_dung:
                raise OllamaKhongKhaDungError("Ollama trả về câu trả lời rỗng.")
            return noi_dung
    except OllamaKhongKhaDungError:
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise OllamaKhongKhaDungError(
                f"Model '{ten_model}' chưa được tải trong Ollama (hãy chạy: ollama pull {ten_model})."
            ) from exc
        raise OllamaKhongKhaDungError(f"Ollama chat lỗi HTTP {exc.response.status_code}: {exc}") from exc
    except httpx.ReadTimeout as exc:
        raise OllamaKhongKhaDungError(
            f"Ollama phản hồi quá {settings.OLLAMA_TIMEOUT_SECONDS:.0f}s (model '{ten_model}' đang nạp hoặc xử lý chậm)."
        ) from exc
    except httpx.HTTPError as exc:
        raise OllamaKhongKhaDungError(f"Không kết nối được Ollama tại {url}: {exc}") from exc
