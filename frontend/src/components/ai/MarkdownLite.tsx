import type { ReactNode } from 'react'

/** 轻量 Markdown 渲染：标题、粗体、行内代码、有序/无序列表、分隔线、段落。
 *  只生成 React 节点，不使用 dangerouslySetInnerHTML。 */
function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  const pattern = /(\*\*[^*]+\*\*|\x60[^\x60]+\x60)/g
  let last = 0
  let index = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index))
    const token = match[0]
    if (token.startsWith('**')) {
      nodes.push(<strong key={keyPrefix + '-b' + index++} className="font-semibold text-foreground">{token.slice(2, -2)}</strong>)
    } else {
      nodes.push(<code key={keyPrefix + '-c' + index++} className="rounded bg-muted px-1 py-0.5 text-[0.85em] text-foreground">{token.slice(1, -1)}</code>)
    }
    last = match.index + token.length
  }
  if (last < text.length) nodes.push(text.slice(last))
  return nodes
}

export function MarkdownLite({ content }: { content: string }) {
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; items: string[] } | null = null
  let paragraph: string[] = []

  const flushParagraph = () => {
    if (!paragraph.length) return
    const key = 'p-' + blocks.length
    blocks.push(<p key={key} className="text-sm leading-7 text-card-foreground">{inline(paragraph.join(' '), key)}</p>)
    paragraph = []
  }
  const flushList = () => {
    if (!list) return
    const current = list
    const key = 'l-' + blocks.length
    const items = current.items.map((item, itemIndex) => (
      <li key={key + '-' + itemIndex} className="pl-0.5">{inline(item, key + '-' + itemIndex)}</li>
    ))
    blocks.push(current.ordered
      ? <ol key={key} className="ml-4 list-decimal space-y-1 text-sm leading-7 text-card-foreground">{items}</ol>
      : <ul key={key} className="ml-4 list-disc space-y-1 text-sm leading-7 text-card-foreground">{items}</ul>)
    list = null
  }

  for (const raw of content.replace(/\r\n/g, '\n').split('\n')) {
    const line = raw.trim()
    if (!line) { flushParagraph(); flushList(); continue }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      flushParagraph(); flushList()
      const key = 'h-' + blocks.length
      const text = inline(heading[2], key)
      blocks.push(heading[1].length <= 2
        ? <h3 key={key} className="text-sm font-semibold text-foreground">{text}</h3>
        : <h4 key={key} className="text-[13px] font-semibold text-foreground">{text}</h4>)
      continue
    }
    if (/^(-{3,}|\*{3,})$/.test(line)) {
      flushParagraph(); flushList()
      blocks.push(<hr key={'hr-' + blocks.length} className="border-border" />)
      continue
    }
    const unordered = /^[-*]\s+(.*)$/.exec(line)
    const ordered = /^\d+[.)]\s+(.*)$/.exec(line)
    if (unordered || ordered) {
      flushParagraph()
      const isOrdered = Boolean(ordered)
      if (!list || list.ordered !== isOrdered) { flushList(); list = { ordered: isOrdered, items: [] } }
      list!.items.push((unordered ?? ordered)![1])
      continue
    }
    flushList()
    paragraph.push(line)
  }
  flushParagraph()
  flushList()
  return <div className="space-y-2.5">{blocks}</div>
}
