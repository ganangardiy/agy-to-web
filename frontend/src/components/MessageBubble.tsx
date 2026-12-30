import React, { useState } from 'react'
import { ChevronDown, ChevronRight, Terminal, Loader2 } from 'lucide-react'
import type { ChatMessage, LiveSnapshot } from '../types'
import { MarkdownRenderer } from './MarkdownRenderer'

interface MessageBubbleProps {
  message: ChatMessage
}

function formatTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

const ActivityDisclosure: React.FC<{
  thinking: string[]
  toolCalls: { name: string; summary: string }[]
  isLive?: boolean
}> = ({ thinking, toolCalls, isLive }) => {
  const [open, setOpen] = useState(Boolean(isLive))
  if (thinking.length === 0 && toolCalls.length === 0) return null

  const labelParts: string[] = []
  if (thinking.length > 0) labelParts.push('Thought process')
  if (toolCalls.length > 0) {
    labelParts.push(`${toolCalls.length} tool${toolCalls.length > 1 ? 's' : ''}`)
  }

  return (
    <div className="mb-3">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors py-0.5"
      >
        {isLive ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757]" />
        ) : open ? (
          <ChevronDown className="w-3.5 h-3.5" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5" />
        )}
        <span>{isLive ? `Working · ${labelParts.join(' · ')}` : labelParts.join(' · ')}</span>
      </button>

      {open && (
        <div className="mt-2 ml-1 pl-3.5 border-l border-[var(--border-subtle)] space-y-2.5 text-xs text-[var(--text-secondary)]">
          {thinking.map((th, idx) => (
            <p key={`th-${idx}`} className="whitespace-pre-wrap leading-relaxed">
              {th}
            </p>
          ))}
          {toolCalls.length > 0 && (
            <div className="space-y-1">
              {toolCalls.map((tc, idx) => (
                <div key={`tc-${idx}`} className="flex items-start gap-2 font-mono text-[11px]">
                  <Terminal className="w-3 h-3 mt-0.5 shrink-0 text-[var(--text-muted)]" />
                  <span className="text-[var(--text-primary)] shrink-0">{tc.name}</span>
                  {tc.summary && (
                    <span className="text-[var(--text-muted)] truncate">{tc.summary}</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export const MessageBubble: React.FC<MessageBubbleProps> = React.memo(({ message }) => {
  if (message.role === 'user') {
    return (
      <div className="flex justify-end py-3 group">
        <div className="max-w-[85%] sm:max-w-[76%] rounded-2xl px-4 py-2.5 bg-[var(--bg-user-msg)] text-[var(--text-primary)]">
          <div className="whitespace-pre-wrap text-[0.94rem] leading-relaxed break-words">
            {message.text}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="py-4 group">
      <ActivityDisclosure thinking={message.thinking} toolCalls={message.tool_calls} />
      {message.text ? (
        <MarkdownRenderer content={message.text} />
      ) : (
        <p className="text-xs italic text-[var(--text-muted)]">(Running tools...)</p>
      )}
      <div className="flex items-center gap-2 mt-2 text-[11px] text-[var(--text-muted)] opacity-0 group-hover:opacity-100 transition-opacity">
        {message.model && <span className="font-mono">{message.model}</span>}
        {message.created_at && <span>· {formatTime(message.created_at)}</span>}
      </div>
    </div>
  )
})

export const LiveAssistantBubble: React.FC<{ snapshot: LiveSnapshot | null }> = ({ snapshot }) => {
  const hasContent = Boolean(snapshot?.text)
  const thinking = snapshot?.thinking ?? []
  const toolCalls = snapshot?.tool_calls ?? []

  return (
    <div className="py-4">
      <ActivityDisclosure thinking={thinking} toolCalls={toolCalls} isLive />
      {hasContent ? (
        <MarkdownRenderer content={snapshot!.text} />
      ) : (
        <div className="inline-flex items-center gap-2 text-sm text-[var(--text-muted)]">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757]" />
          <span>Thinking...</span>
        </div>
      )}
    </div>
  )
}
