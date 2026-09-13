import type { AiReport as AiReportData } from '../api/types'

interface Props {
  report?: AiReportData
  loading: boolean
  onRequest: () => void
}

export function AiReport({ report, loading, onRequest }: Props) {
  if (!report) return null
  let body
  if (loading) {
    body = (
      <div className="ai-report-loading">
        <span className="ai-dot" /><span className="ai-dot" /><span className="ai-dot" />
      </div>
    )
  } else if (report.status === 'ok' && report.content) {
    body = <div className="ai-text">{report.content}</div>
  } else if (report.status === 'not_requested') {
    body = (
      <div className="ai-report-choice">
        <p>需要更进一步的解读？</p>
        <button className="ai-analyze-btn" onClick={onRequest}>使用 AI 分析</button>
      </div>
    )
  } else {
    body = (
      <div className="ai-report-notice">
        {report.status === 'unavailable'
          ? '后端 AI 未配置，已返回基础市场数据。'
          : 'AI 报告暂不可用，已返回基础市场数据。'}
        {report.error && <><br /><span className="ai-report-detail">{report.error}</span></>}
      </div>
    )
  }
  return (
    <div className="container">
      <div className="ai-report-box">
        <div className="ai-report-header">
          <span className="ai-icon">🤖</span>
          <span className="ai-title">AI 分析报告</span>
          <span className="ai-badge">DEEPSEEK</span>
        </div>
        <div className="ai-report-body">{body}</div>
      </div>
    </div>
  )
}
