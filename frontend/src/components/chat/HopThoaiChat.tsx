import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, Bot, FileText, Loader2, MessageSquare, RotateCcw, Send, ThumbsDown, ThumbsUp, X } from 'lucide-react'
import { chatApi } from '../../api/endpoints'
import type { ChatNguonTrichDan, ChatTinNhan } from '../../api/types'

export const SU_KIEN_MO_CHAT_TAI_LIEU = 'thu-vien:mo-chat-tai-lieu'

export interface NguCanhTaiLieuChat {
  id: number
  tieuDe: string
}

export function moChatTaiLieu(taiLieu: NguCanhTaiLieuChat) {
  window.dispatchEvent(new CustomEvent<NguCanhTaiLieuChat>(SU_KIEN_MO_CHAT_TAI_LIEU, { detail: taiLieu }))
}

const GOI_Y_MAC_DINH = [
  'Tài liệu về lưu trữ điện tử còn bản mượn không?',
  'Tìm khóa luận về chuyển đổi số',
  'Có sách nào về quản trị văn phòng có bản mềm?',
]

function TheNguon({ nguon, onChon }: { nguon: ChatNguonTrichDan; onChon: () => void }) {
  return (
    <Link
      to={`/tai-lieu/${nguon.tai_lieu_id}`}
      onClick={onChon}
      className="block rounded-md border border-line bg-paper/70 px-2.5 py-2 text-xs no-underline transition-colors hover:border-brand-300 hover:bg-surface"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="font-semibold text-brand-700 line-clamp-2">{nguon.tieu_de}</span>
        <span className="shrink-0 rounded bg-brand-50 px-1.5 py-0.5 font-mono text-[10px] text-brand-700">
          {nguon.ky_hieu}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted">
        <span>
          Còn {nguon.so_ban_con}/{nguon.so_ban} bản
        </span>
        {nguon.co_ban_mem && (
          <span className="inline-flex items-center gap-1 text-success">
            <FileText className="h-3 w-3" aria-hidden="true" />
            Có bản mềm
          </span>
        )}
        {nguon.so_trang != null && <span className="text-brand-600">· Trang {nguon.so_trang}</span>}
      </div>
    </Link>
  )
}

export function HopThoaiChat() {
  const [mo, setMo] = useState(false)
  const [phienId, setPhienId] = useState<string | null>(null)
  const [taiLieuNguCanh, setTaiLieuNguCanh] = useState<NguCanhTaiLieuChat | null>(null)
  const [tinNhan, setTinNhan] = useState<ChatTinNhan[]>([])
  const [nhap, setNhap] = useState('')
  const [dangGui, setDangGui] = useState(false)
  const [loi, setLoi] = useState<string | null>(null)
  const cuoiDanhSachRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onMoTaiLieu = (e: Event) => {
      const detail = (e as CustomEvent<NguCanhTaiLieuChat>).detail
      if (!detail) return
      setTaiLieuNguCanh(detail)
      setPhienId(null)
      setTinNhan([])
      setLoi(null)
      setMo(true)
    }
    window.addEventListener(SU_KIEN_MO_CHAT_TAI_LIEU, onMoTaiLieu)
    return () => window.removeEventListener(SU_KIEN_MO_CHAT_TAI_LIEU, onMoTaiLieu)
  }, [])

  useEffect(() => {
    if (mo) {
      cuoiDanhSachRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [tinNhan, mo, dangGui])

  const datLaiPhien = () => {
    setPhienId(null)
    setTaiLieuNguCanh(null)
    setTinNhan([])
    setLoi(null)
  }

  const guiCauHoi = async (noiDungRaw?: string) => {
    const cauHoi = (noiDungRaw ?? nhap).trim()
    if (!cauHoi || dangGui) return

    setNhap('')
    setLoi(null)
    const idTam = -Date.now()
    setTinNhan((prev) => [
      ...prev,
      { id: idTam, vai_tro: 'user', noi_dung: cauHoi, nguon: [], khong_tim_thay: false, phan_hoi: null },
    ])
    setDangGui(true)

    try {
      const res = await chatApi.hoi({
        phien_id: phienId,
        cau_hoi: cauHoi,
        tai_lieu_id: taiLieuNguCanh?.id ?? null,
      })
      setPhienId(res.phien_id)
      setTinNhan((prev) => [
        ...prev,
        {
          id: res.tin_nhan_id,
          vai_tro: 'assistant',
          noi_dung: res.tra_loi,
          nguon: res.nguon,
          khong_tim_thay: res.khong_tim_thay,
          phan_hoi: null,
        },
      ])
    } catch (err) {
      setLoi(err instanceof Error ? err.message : 'Không gửi được câu hỏi.')
    } finally {
      setDangGui(false)
    }
  }

  const danhGia = async (tinNhanId: number, giaTri: -1 | 1) => {
    try {
      await chatApi.phanHoi(tinNhanId, giaTri)
      setTinNhan((prev) => prev.map((m) => (m.id === tinNhanId ? { ...m, phan_hoi: giaTri } : m)))
    } catch {
      /* bỏ qua lỗi nhỏ khi đánh giá */
    }
  }

  return (
    <>
      {!mo && (
        <button
          type="button"
          onClick={() => setMo(true)}
          aria-label="Mở trợ lý thư viện AI"
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full bg-brand-700 px-4 py-3 text-sm font-semibold text-white shadow-lg transition-transform hover:scale-105 hover:bg-brand-800 focus:outline-none focus:ring-2 focus:ring-gold-500"
        >
          <MessageSquare className="h-5 w-5 text-gold-300" aria-hidden="true" />
          <span className="hidden sm:inline">Hỏi trợ lý thư viện</span>
        </button>
      )}

      {mo && (
        <section
          aria-label="Trợ lý thư viện AI"
          className="fixed bottom-4 right-4 z-50 flex h-[min(34rem,calc(100vh-2rem))] w-[min(25rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-2xl"
        >
          {/* Header */}
          <header className="flex items-center justify-between gap-2 bg-brand-700 px-4 py-3 text-white">
            <div className="flex min-w-0 items-center gap-2">
              <Bot className="h-5 w-5 shrink-0 text-gold-300" aria-hidden="true" />
              <div className="min-w-0">
                <h2 className="truncate text-sm font-semibold">Trợ lý Thư viện (Ollama RAG)</h2>
                <p className="truncate text-[11px] text-brand-200">
                  {taiLieuNguCanh ? `Đang hỏi: ${taiLieuNguCanh.tieuDe}` : 'Tra cứu danh mục & bản mềm PDF'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={datLaiPhien}
                title="Cuộc trò chuyện mới"
                aria-label="Cuộc trò chuyện mới"
                className="rounded p-1.5 text-brand-200 hover:bg-white/10 hover:text-white"
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setMo(false)}
                aria-label="Đóng trợ lý thư viện"
                className="rounded p-1.5 text-brand-200 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </header>

          {/* Danh sách tin nhắn */}
          <div className="flex-1 space-y-3 overflow-y-auto p-3.5 text-sm">
            {tinNhan.length === 0 && (
              <div className="space-y-3">
                <div className="rounded-lg bg-paper p-3 text-ink-soft">
                  <p className="font-medium text-ink">Xin chào! Tôi có thể giúp bạn:</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs">
                    <li>Tìm tài liệu theo chủ đề, tác giả, năm hoặc câu hỏi tự nhiên.</li>
                    <li>Kiểm tra số bản còn tại thư viện và bản mềm PDF.</li>
                    <li>Hỏi đáp nội dung bên trong các bản mềm đã số hóa.</li>
                  </ul>
                </div>
                {!taiLieuNguCanh && (
                  <div className="space-y-1.5">
                    <p className="text-xs font-medium text-muted">Gợi ý câu hỏi:</p>
                    {GOI_Y_MAC_DINH.map((g) => (
                      <button
                        key={g}
                        type="button"
                        onClick={() => void guiCauHoi(g)}
                        className="block w-full rounded-lg border border-line bg-surface px-3 py-2 text-left text-xs text-ink transition-colors hover:border-brand-300 hover:bg-brand-50/40"
                      >
                        {g}
                      </button>
                    ))}
                  </div>
                )}
                {taiLieuNguCanh && (
                  <button
                    type="button"
                    onClick={() => void guiCauHoi('Hãy tóm tắt nội dung chính và thông tin mượn của tài liệu này.')}
                    className="flex w-full items-center gap-2 rounded-lg border border-brand-200 bg-brand-50/50 px-3 py-2 text-left text-xs font-medium text-brand-700 hover:bg-brand-50"
                  >
                    <BookOpen className="h-4 w-4 shrink-0" aria-hidden="true" />
                    Tóm tắt tài liệu & tình trạng mượn
                  </button>
                )}
              </div>
            )}

            {tinNhan.map((m) => (
              <div key={m.id} className={m.vai_tro === 'user' ? 'flex justify-end' : 'space-y-2'}>
                <div
                  className={
                    m.vai_tro === 'user'
                      ? 'max-w-[85%] rounded-2xl rounded-br-sm bg-brand-700 px-3.5 py-2 text-white'
                      : 'rounded-2xl rounded-bl-sm bg-paper px-3.5 py-2.5 text-ink whitespace-pre-wrap'
                  }
                >
                  {m.noi_dung}
                </div>

                {m.vai_tro === 'assistant' && m.nguon.length > 0 && (
                  <div className="space-y-1.5 pl-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Nguồn tham khảo</p>
                    {m.nguon.map((n) => (
                      <TheNguon key={`${m.id}-${n.tai_lieu_id}`} nguon={n} onChon={() => setMo(false)} />
                    ))}
                  </div>
                )}

                {m.vai_tro === 'assistant' && m.id > 0 && (
                  <div className="flex items-center gap-1 pl-1 text-xs text-muted">
                    <span>Hữu ích?</span>
                    <button
                      type="button"
                      onClick={() => void danhGia(m.id, 1)}
                      aria-label="Câu trả lời hữu ích"
                      className={`rounded p-1 hover:bg-paper ${m.phan_hoi === 1 ? 'text-success' : ''}`}
                    >
                      <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void danhGia(m.id, -1)}
                      aria-label="Câu trả lời chưa hữu ích"
                      className={`rounded p-1 hover:bg-paper ${m.phan_hoi === -1 ? 'text-danger' : ''}`}
                    >
                      <ThumbsDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                )}
              </div>
            ))}

            {dangGui && (
              <div className="flex items-center gap-2 rounded-lg bg-paper px-3 py-2 text-xs text-muted">
                <Loader2 className="h-4 w-4 animate-spin text-brand-600" aria-hidden="true" />
                Đang tra cứu kho tư liệu & tổng hợp câu trả lời...
              </div>
            )}

            {loi && (
              <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
                {loi}
              </p>
            )}
            <div ref={cuoiDanhSachRef} />
          </div>

          {/* Form nhập câu hỏi */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void guiCauHoi()
            }}
            className="flex items-center gap-2 border-t border-line bg-surface p-2.5"
          >
            <input
              type="text"
              value={nhap}
              onChange={(e) => setNhap(e.target.value)}
              placeholder="Nhập câu hỏi về tư liệu..."
              maxLength={1000}
              className="flex-1 rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-brand-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={dangGui || !nhap.trim()}
              aria-label="Gửi câu hỏi"
              className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand-700 text-white transition-colors hover:bg-brand-800 disabled:opacity-40"
            >
              <Send className="h-4 w-4" aria-hidden="true" />
            </button>
          </form>
        </section>
      )}
    </>
  )
}
