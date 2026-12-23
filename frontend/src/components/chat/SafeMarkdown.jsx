import { Fragment } from 'react'

function renderInline(text) {
  const tokens = String(text || '').split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return tokens.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-stone-900">
          {part.slice(2, -2)}
        </strong>
      )
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-[#FAF7F2] px-1 py-0.5 font-mono text-xs text-stone-800"
        >
          {part.slice(1, -1)}
        </code>
      )
    }
    return <Fragment key={idx}>{part}</Fragment>
  })
}

/**
 * Safe Markdown subset renderer using pure React elements (no raw HTML injection).
 * Supports paragraphs, unordered bullet lists (- / *), ordered lists (1.), **bold**, and `code`.
 */
export default function SafeMarkdown({ content }) {
  const lines = String(content || '').split(/\r?\n/)
  const blocks = []
  let idx = 0

  while (idx < lines.length) {
    const line = lines[idx]
    if (!line.trim()) {
      idx += 1
      continue
    }

    if (/^\s*[-*]\s+/.test(line)) {
      const items = []
      while (idx < lines.length && /^\s*[-*]\s+/.test(lines[idx])) {
        items.push(lines[idx].replace(/^\s*[-*]\s+/, ''))
        idx += 1
      }
      blocks.push({ type: 'ul', items })
      continue
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items = []
      while (idx < lines.length && /^\s*\d+\.\s+/.test(lines[idx])) {
        items.push(lines[idx].replace(/^\s*\d+\.\s+/, ''))
        idx += 1
      }
      blocks.push({ type: 'ol', items })
      continue
    }

    const paraLines = []
    while (
      idx < lines.length &&
      lines[idx].trim() &&
      !/^\s*[-*]\s+/.test(lines[idx]) &&
      !/^\s*\d+\.\s+/.test(lines[idx])
    ) {
      paraLines.push(lines[idx])
      idx += 1
    }
    blocks.push({ type: 'p', text: paraLines.join(' ') })
  }

  return (
    <div className="space-y-2">
      {blocks.map((block, bIdx) => {
        if (block.type === 'ul') {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-5">
              {block.items.map((item, iIdx) => (
                <li key={iIdx}>{renderInline(item)}</li>
              ))}
            </ul>
          )
        }
        if (block.type === 'ol') {
          return (
            <ol key={bIdx} className="list-decimal space-y-1 pl-5">
              {block.items.map((item, iIdx) => (
                <li key={iIdx}>{renderInline(item)}</li>
              ))}
            </ol>
          )
        }
        return <p key={bIdx}>{renderInline(block.text)}</p>
      })}
    </div>
  )
}
