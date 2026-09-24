import type { Favorite, HistoryItem } from '../api/types'
import { formatMoney } from '../utils/format'

interface Props {
  kind: 'history' | 'favorites'
  history: HistoryItem[]
  favorites: Favorite[]
  loading: boolean
  onClose: () => void
  onSelect: (keyword: string) => void
}

export function SidePanel({ kind, history, favorites, loading, onClose, onSelect }: Props) {
  const isHistory = kind === 'history'
  const empty = isHistory ? history.length === 0 : favorites.length === 0
  return (
    <aside className="history-panel">
      <div className="history-header">
        <span>{isHistory ? '📝 历史记录' : '⭐ 我的收藏'}</span>
        <button className="nav-btn panel-close" onClick={onClose}>关闭</button>
      </div>
      <div className="history-list">
        {loading && <div className="panel-empty">加载中…</div>}
        {!loading && empty && (
          <div className="panel-empty">{isHistory ? '暂无搜索记录' : '暂无收藏商品'}</div>
        )}
        {!loading && isHistory && history.map((item, index) => (
          <button
            className="history-item"
            key={`${item.created_at}-${item.keyword}-${index}`}
            onClick={() => onSelect(item.keyword)}
          >
            <span className="h-keyword">{item.display_name || item.keyword}</span>
            <span className="h-time">{item.created_at || ''}</span>
          </button>
        ))}
        {!loading && !isHistory && favorites.map((item) => (
          <button
            className="history-item fav-item"
            key={item.template_id}
            onClick={() => onSelect(item.name)}
          >
            <span className="h-keyword">⭐ {item.name}</span>
            <span className="h-time">¥{formatMoney(item.current_price)} | {item.added_at || ''}</span>
          </button>
        ))}
      </div>
    </aside>
  )
}
