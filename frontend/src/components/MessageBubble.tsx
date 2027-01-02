import React, { useMemo, useState } from 'react'
import {
  ChevronDown,
  ChevronRight,
  Terminal,
  Loader2,
  CheckCircle2,
  Circle,
  XCircle,
  MinusCircle,
  FileSearch,
  FileEdit,
  Brain,
  Wrench,
  HelpCircle,
  Send,
  ShieldAlert,
} from 'lucide-react'
import type { ChatMessage, LiveSnapshot, QuestionBlock, StepItem } from '../types'
import { MarkdownRenderer } from './MarkdownRenderer'

interface MessageBubbleProps {
  message: ChatMessage
  onAnswerQuestion?: (prompt: string, optionIndices?: number[]) => Promise<void>
}

function formatTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

type ToolKind = 'explore' | 'edit' | 'run' | 'other'

function classifyTool(name: string): ToolKind {
  const n = name.toLowerCase()
  if (
    n === 'read_file' ||
    n === 'view_file' ||
    n === 'list_dir' ||
    n === 'find_by_name' ||
    n === 'grep_search' ||
    n === 'search_web'
  ) {
    return 'explore'
  }
  if (n === 'edit_file' || n === 'write_file' || n === 'replace_file_content' || n === 'multi_replace_file_content') {
    return 'edit'
  }
  if (n === 'run_command' || n === 'bash' || n === 'execute') {
    return 'run'
  }
  return 'other'
}

function shortTarget(kind: ToolKind, summary: string): string {
  const s = summary.trim()
  if (!s) return ''
  if (kind === 'explore' || kind === 'edit') {
    if (s.includes('/') && !s.includes(' ')) {
      const parts = s.split('/').filter(Boolean)
      return parts[parts.length - 1] || s
    }
  }
  return s.length > 72 ? `${s.slice(0, 69)}…` : s
}

function verbLabel(kind: ToolKind, live: boolean, fallbackName: string): string {
  if (kind === 'explore') return live ? 'Exploring' : 'Explored'
  if (kind === 'edit') return live ? 'Editing' : 'Edited'
  if (kind === 'run') return live ? 'Running' : 'Ran'
  return fallbackName
}

const StepsChecklist: React.FC<{ steps: StepItem[]; isLive?: boolean }> = ({ steps, isLive }) => {
  const [open, setOpen] = useState(Boolean(isLive))
  if (!steps || steps.length === 0) return null

  const doneCount = steps.filter((s) => s.status === 'done' || s.status === 'skipped').length
  const total = steps.length
  const hasRunning = steps.some((s) => s.status === 'in_progress')
  const hasFailed = steps.some((s) => s.status === 'failed')
  const allDone = doneCount === total && !hasFailed

  return (
    <div className="mb-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]/70 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] transition-colors"
      >
        <span className="inline-flex items-center gap-2 min-w-0 font-medium text-[var(--text-primary)]">
          {hasRunning || isLive ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757] shrink-0" />
          ) : hasFailed ? (
            <XCircle className="w-3.5 h-3.5 text-red-500 shrink-0" />
          ) : allDone ? (
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
          ) : (
            <Circle className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
          )}
          <span>
            Steps · {doneCount}/{total}
          </span>
        </span>
        {open ? (
          <ChevronDown className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
        )}
      </button>

      {open && (
        <div className="px-3 pb-2.5 pt-1 border-t border-[var(--border-subtle)]/70 space-y-1.5">
          {steps.map((step, idx) => (
            <div key={`${idx}-${step.title}`} className="flex items-start gap-2 text-xs">
              {step.status === 'done' ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0 mt-0.5" />
              ) : step.status === 'in_progress' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757] shrink-0 mt-0.5" />
              ) : step.status === 'failed' ? (
                <XCircle className="w-3.5 h-3.5 text-red-500 shrink-0 mt-0.5" />
              ) : step.status === 'skipped' ? (
                <MinusCircle className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0 mt-0.5" />
              ) : (
                <Circle className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0 mt-0.5" />
              )}
              <span
                className={
                  step.status === 'in_progress'
                    ? 'text-[var(--text-primary)] font-medium'
                    : step.status === 'done' || step.status === 'skipped'
                      ? 'text-[var(--text-secondary)]'
                      : 'text-[var(--text-muted)]'
                }
              >
                {step.title}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

const ActivityDisclosure: React.FC<{
  thinking: string[]
  toolCalls: { name: string; summary: string }[]
  isLive?: boolean
}> = ({ thinking, toolCalls, isLive }) => {
  const [open, setOpen] = useState(Boolean(isLive))

  const headerLabel = useMemo(() => {
    if (isLive && toolCalls.length > 0) {
      const latest = toolCalls[toolCalls.length - 1]
      const kind = classifyTool(latest.name)
      const verb = verbLabel(kind, true, latest.name)
      const target = shortTarget(kind, latest.summary)
      return target ? `${verb} ${target}` : `${verb}...`
    }

    let explored = 0
    let edited = 0
    let ran = 0
    let other = 0
    for (const tc of toolCalls) {
      const kind = classifyTool(tc.name)
      if (kind === 'explore') explored++
      else if (kind === 'edit') edited++
      else if (kind === 'run') ran++
      else other++
    }

    const parts: string[] = []
    if (thinking.length > 0) parts.push(isLive ? 'Thinking' : 'Thought')
    if (explored > 0) parts.push(`Explored ${explored} ${explored === 1 ? 'file' : 'files'}`)
    if (edited > 0) parts.push(`Edited ${edited} ${edited === 1 ? 'file' : 'files'}`)
    if (ran > 0) parts.push(`Ran ${ran} ${ran === 1 ? 'command' : 'commands'}`)
    if (other > 0) parts.push(`${other} ${other === 1 ? 'action' : 'actions'}`)
    return parts.join(' · ')
  }, [thinking.length, toolCalls, isLive])

  if (thinking.length === 0 && toolCalls.length === 0) return null

  return (
    <div className="mb-3">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors py-0.5 max-w-full"
      >
        {isLive ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757] shrink-0" />
        ) : open ? (
          <ChevronDown className="w-3.5 h-3.5 shrink-0" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 shrink-0" />
        )}
        <span className="truncate">{headerLabel}</span>
      </button>

      {open && (
        <div className="mt-2 ml-1 pl-3.5 border-l border-[var(--border-subtle)] space-y-2.5 text-xs text-[var(--text-secondary)]">
          {thinking.map((th, idx) => (
            <div key={`th-${idx}`} className="flex items-start gap-2">
              <Brain className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[var(--text-muted)]" />
              <p className="whitespace-pre-wrap leading-relaxed">{th}</p>
            </div>
          ))}
          {toolCalls.length > 0 && (
            <div className="space-y-1.5">
              {toolCalls.map((tc, idx) => {
                const kind = classifyTool(tc.name)
                const isCurrent = Boolean(isLive && idx === toolCalls.length - 1)
                const verb = verbLabel(kind, isCurrent, tc.name)
                const target = shortTarget(kind, tc.summary)
                return (
                  <div
                    key={`tc-${idx}`}
                    title={tc.summary || tc.name}
                    className="flex items-start gap-2 text-[11.5px]"
                  >
                    {isCurrent ? (
                      <Loader2 className="w-3.5 h-3.5 mt-0.5 shrink-0 animate-spin text-[#d97757]" />
                    ) : kind === 'explore' ? (
                      <FileSearch className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[var(--text-muted)]" />
                    ) : kind === 'edit' ? (
                      <FileEdit className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[#d97757]" />
                    ) : kind === 'run' ? (
                      <Terminal className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[var(--text-muted)]" />
                    ) : (
                      <Wrench className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[var(--text-muted)]" />
                    )}
                    <span className="font-medium text-[var(--text-primary)] shrink-0">{verb}</span>
                    {target && (
                      <span className="font-mono text-[11px] text-[var(--text-muted)] truncate">
                        {target}
                      </span>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

const QuestionCard: React.FC<{
  block: QuestionBlock
  onSubmit?: (prompt: string, optionIndices?: number[]) => Promise<void>
}> = ({ block, onSubmit }) => {
  const [selections, setSelections] = useState<Record<number, string[]>>({})
  const [customInputs, setCustomInputs] = useState<Record<number, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  const interactive = !block.answered && !submitted && Boolean(onSubmit)

  const toggleOption = (qIdx: number, opt: string, isMulti: boolean) => {
    if (!interactive) return
    setSelections((prev) => {
      const cur = prev[qIdx] || []
      if (isMulti) {
        return {
          ...prev,
          [qIdx]: cur.includes(opt) ? cur.filter((x) => x !== opt) : [...cur, opt],
        }
      }
      return { ...prev, [qIdx]: [opt] }
    })
    if (!isMulti) {
      setCustomInputs((prev) => ({ ...prev, [qIdx]: '' }))
    }
  }

  const canSubmit = block.questions.every((_, idx) => {
    const picked = selections[idx] || []
    const custom = (customInputs[idx] || '').trim()
    return picked.length > 0 || custom.length > 0
  })

  const handleSubmit = async () => {
    if (!onSubmit || !canSubmit || submitting) return
    setSubmitting(true)
    try {
      const lines: string[] = []
      const indices: number[] = []
      let allSinglePreset = true

      block.questions.forEach((q, idx) => {
        const picked = [...(selections[idx] || [])]
        const custom = (customInputs[idx] || '').trim()
        if (custom) {
          picked.push(custom)
          allSinglePreset = false
        }
        if (q.is_multi_select || picked.length !== 1) {
          allSinglePreset = false
        } else {
          const optIdx = q.options.indexOf(picked[0])
          if (optIdx >= 0) indices.push(optIdx)
          else allSinglePreset = false
        }
        const answerText = picked.join(', ')
        lines.push(
          block.questions.length > 1
            ? `Q${idx + 1}: ${q.question}\nA${idx + 1}: ${answerText}`
            : answerText,
        )
      })

      await onSubmit(lines.join('\n\n'), allSinglePreset ? indices : undefined)
      setSubmitted(true)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="my-3 rounded-2xl border border-[#d97757]/35 bg-[var(--bg-surface)] p-4 space-y-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
          <HelpCircle className="w-4 h-4 text-[#d97757]" />
          <span>{interactive ? 'Agy needs your input' : 'Question'}</span>
        </div>
        {!interactive && (
          <span className="text-[11px] text-[var(--text-muted)]">Answered</span>
        )}
      </div>

      <div className="space-y-4">
        {block.questions.map((q, qIdx) => {
          const picked = selections[qIdx] || []
          const customVal = customInputs[qIdx] || ''
          return (
            <div key={qIdx} className="space-y-2">
              <div className="text-[13.5px] font-medium text-[var(--text-primary)] leading-snug">
                {block.questions.length > 1 ? `${qIdx + 1}. ` : ''}
                {q.question}
                {q.is_multi_select && (
                  <span className="ml-1.5 text-[11px] font-normal text-[var(--text-muted)]">
                    (select multiple)
                  </span>
                )}
              </div>

              <div className="space-y-1.5">
                {q.options.map((opt, oIdx) => {
                  const isSelected = picked.includes(opt)
                  const isRecommended = opt.toLowerCase().includes('(recommended)')
                  return (
                    <button
                      key={oIdx}
                      type="button"
                      disabled={!interactive}
                      onClick={() => toggleOption(qIdx, opt, q.is_multi_select)}
                      className={`w-full flex items-start gap-2.5 px-3 py-2 rounded-xl border text-left text-xs leading-relaxed transition-colors ${
                        isSelected
                          ? 'border-[#d97757] bg-[#d97757]/10 text-[var(--text-primary)] font-medium'
                          : isRecommended && interactive
                            ? 'border-[#d97757]/30 bg-[var(--bg-canvas)] hover:border-[#d97757]/60 text-[var(--text-primary)]'
                            : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]'
                      } disabled:cursor-default`}
                    >
                      <span
                        className={`w-4 h-4 mt-0.5 shrink-0 flex items-center justify-center border text-[10px] ${
                          q.is_multi_select ? 'rounded' : 'rounded-full'
                        } ${
                          isSelected
                            ? 'border-[#d97757] bg-[#d97757] text-white'
                            : 'border-[var(--text-muted)]/50'
                        }`}
                      >
                        {isSelected ? '✓' : oIdx + 1}
                      </span>
                      <span className="flex-1 break-words">{opt}</span>
                    </button>
                  )
                })}

                {interactive && (
                  <input
                    type="text"
                    value={customVal}
                    onChange={(e) => {
                      const val = e.target.value
                      setCustomInputs((prev) => ({ ...prev, [qIdx]: val }))
                      if (!q.is_multi_select && val.trim()) {
                        setSelections((prev) => ({ ...prev, [qIdx]: [] }))
                      }
                    }}
                    placeholder="Or type your own answer..."
                    className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-[#d97757]"
                  />
                )}
              </div>
            </div>
          )
        })}
      </div>

      {interactive && (
        <div className="flex justify-end pt-1">
          <button
            type="button"
            disabled={!canSubmit || submitting}
            onClick={() => void handleSubmit()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#d97757] hover:bg-[#c76444] disabled:opacity-40 text-white text-xs font-medium transition-colors"
          >
            {submitting ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Sending...</span>
              </>
            ) : (
              <>
                <Send className="w-3.5 h-3.5" />
                <span>Submit Answer</span>
              </>
            )}
          </button>
        </div>
      )}
    </div>
  )
}

export const MessageBubble: React.FC<MessageBubbleProps> = React.memo(({ message, onAnswerQuestion }) => {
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
      {message.steps && message.steps.length > 0 && (
        <StepsChecklist steps={message.steps} />
      )}
      <ActivityDisclosure thinking={message.thinking} toolCalls={message.tool_calls} />
      {message.text ? (
        <MarkdownRenderer content={message.text} />
      ) : !message.question_block ? (
        <p className="text-xs italic text-[var(--text-muted)]">(Running tools...)</p>
      ) : null}
      {message.question_block && (
        <QuestionCard block={message.question_block} onSubmit={onAnswerQuestion} />
      )}
      <div className="flex items-center gap-2 mt-2 text-[11px] text-[var(--text-muted)] opacity-0 group-hover:opacity-100 transition-opacity">
        {message.model && <span className="font-mono">{message.model}</span>}
        {message.created_at && <span>· {formatTime(message.created_at)}</span>}
      </div>
    </div>
  )
})

export const LiveAssistantBubble: React.FC<{
  snapshot: LiveSnapshot | null
  onAnswerQuestion?: (prompt: string, optionIndices?: number[]) => Promise<void>
  onSendConfirmation?: (text: string) => Promise<void>
}> = ({ snapshot, onAnswerQuestion, onSendConfirmation }) => {
  const hasContent = Boolean(snapshot?.text)
  const thinking = snapshot?.thinking ?? []
  const toolCalls = snapshot?.tool_calls ?? []
  const steps = snapshot?.steps ?? []
  const questionBlock = snapshot?.question_block ?? null
  const pendingConf = snapshot?.pending_confirmation ?? null

  return (
    <div className="py-4">
      {steps.length > 0 && <StepsChecklist steps={steps} isLive />}
      <ActivityDisclosure thinking={thinking} toolCalls={toolCalls} isLive />
      {hasContent ? (
        <MarkdownRenderer content={snapshot!.text} />
      ) : !questionBlock && !pendingConf ? (
        <div className="inline-flex items-center gap-2 text-sm text-[var(--text-muted)]">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757]" />
          <span>Thinking...</span>
        </div>
      ) : null}

      {questionBlock && (
        <QuestionCard block={questionBlock} onSubmit={onAnswerQuestion} />
      )}

      {pendingConf && onSendConfirmation && (
        <div className="my-3 rounded-2xl border border-amber-500/35 bg-[var(--bg-surface)] p-4 space-y-3 shadow-sm">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-700 dark:text-amber-400">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>Confirmation required</span>
          </div>
          <pre className="p-2.5 rounded-xl bg-[var(--code-bg)] text-[#ecebe6] text-[11px] font-mono overflow-x-auto whitespace-pre-wrap">
            {pendingConf}
          </pre>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void onSendConfirmation('y\r')}
              className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium transition-colors"
            >
              Allow (Yes)
            </button>
            <button
              type="button"
              onClick={() => void onSendConfirmation('n\r')}
              className="px-3 py-1.5 rounded-lg bg-red-500/15 hover:bg-red-500/25 text-red-600 dark:text-red-400 border border-red-500/30 text-xs font-medium transition-colors"
            >
              Deny (No)
            </button>
            <button
              type="button"
              onClick={() => void onSendConfirmation('\r')}
              className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] hover:bg-[var(--bg-surface-hover)] text-xs text-[var(--text-secondary)] transition-colors"
            >
              Press Enter
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
