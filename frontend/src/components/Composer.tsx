import React, { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowUp, Square, Folder, ChevronDown, Check, Search } from 'lucide-react'
import type { ModelInfo } from '../types'

interface ComposerProps {
  value: string
  onChange: (val: string) => void
  onSend: () => void
  onStop: () => void
  isRunning: boolean
  disabled?: boolean
  placeholder?: string
  showCwd?: boolean
  cwd?: string
  onCwdChange?: (val: string) => void
  models: ModelInfo[]
  modelsLoading?: boolean
  modelsError?: string
  onRefreshModels?: () => void
  selectedModel: string
  onSelectModel: (modelId: string) => void
}

export const Composer: React.FC<ComposerProps> = ({
  value,
  onChange,
  onSend,
  onStop,
  isRunning,
  disabled,
  placeholder = 'Reply to Agy...',
  showCwd,
  cwd,
  onCwdChange,
  models,
  modelsLoading = false,
  modelsError = '',
  onRefreshModels,
  selectedModel,
  onSelectModel,
}) => {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const popoverRef = useRef<HTMLDivElement | null>(null)
  const searchRef = useRef<HTMLInputElement | null>(null)

  const [menuOpen, setMenuOpen] = useState(false)
  const [modelQuery, setModelQuery] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }, [value])

  useEffect(() => {
    if (!menuOpen) return
    const handleOutside = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [menuOpen])

  useEffect(() => {
    if (menuOpen) {
      setTimeout(() => searchRef.current?.focus(), 20)
      if (models.length === 0 && !modelsLoading && onRefreshModels) {
        onRefreshModels()
      }
    } else {
      setModelQuery('')
    }
  }, [menuOpen, models.length, modelsLoading, onRefreshModels])

  const selectedLabel = useMemo(() => {
    if (!selectedModel) return 'Default model'
    return models.find((m) => m.id === selectedModel)?.label || selectedModel
  }, [models, selectedModel])

  const filteredModels = useMemo(() => {
    const q = modelQuery.trim().toLowerCase()
    if (!q) return models
    return models.filter(
      (m) => m.label.toLowerCase().includes(q) || m.id.toLowerCase().includes(q),
    )
  }, [models, modelQuery])

  const showTempNotice = (msg: string) => {
    setNotice(msg)
    window.setTimeout(() => setNotice(''), 2200)
  }

  const handleSelect = (id: string, label: string) => {
    onSelectModel(id)
    setMenuOpen(false)
    showTempNotice(`Model: ${label}`)
    textareaRef.current?.focus()
  }

  const tryHandleSlashModel = (): boolean => {
    const trimmed = value.trim()
    if (!trimmed.toLowerCase().startsWith('/model')) return false
    const rest = trimmed.slice(6).trim()
    if (!rest) {
      onChange('')
      setMenuOpen(true)
      return true
    }
    if (rest.toLowerCase() === 'default' || rest.toLowerCase() === 'reset') {
      onChange('')
      handleSelect('', 'Default model')
      return true
    }
    const q = rest.toLowerCase()
    const exact = models.find(
      (m) => m.id.toLowerCase() === q || m.label.toLowerCase() === q,
    )
    if (exact) {
      onChange('')
      handleSelect(exact.id, exact.label)
      return true
    }
    const matches = models.filter(
      (m) => m.id.toLowerCase().includes(q) || m.label.toLowerCase().includes(q),
    )
    if (matches.length === 1) {
      onChange('')
      handleSelect(matches[0].id, matches[0].label)
      return true
    }
    onChange('')
    setModelQuery(rest)
    setMenuOpen(true)
    return true
  }

  const handleSubmit = () => {
    if (tryHandleSlashModel()) return
    if (!isRunning && value.trim() && !disabled) {
      onSend()
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  return (
    <div className="w-full max-w-[720px] mx-auto relative">
      {notice && (
        <div className="absolute -top-9 left-1 text-xs px-2.5 py-1 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] shadow-sm">
          {notice}
        </div>
      )}

      <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-[0_2px_12px_rgba(0,0,0,0.06)] focus-within:border-[#d97757]/50 transition-colors">
        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder={isRunning ? 'Agy is working...' : placeholder}
          className="w-full resize-none bg-transparent px-4 pt-3.5 pb-2 text-[0.95rem] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none max-h-[220px]"
        />

        <div className="flex items-center justify-between gap-2 px-3 pb-2.5 pt-0.5">
          <div className="flex items-center gap-1.5 min-w-0 flex-1 flex-wrap">
            {/* Model Selector Pill */}
            <div className="relative" ref={popoverRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((v) => !v)}
                title="Switch model (or type /model)"
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors max-w-[220px]"
              >
                <span className="truncate">{selectedLabel}</span>
                <ChevronDown className="w-3.5 h-3.5 shrink-0 opacity-60" />
              </button>

              {menuOpen && (
                <div className="absolute bottom-full left-0 mb-2 w-72 max-h-80 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-xl flex flex-col overflow-hidden z-30">
                  <div className="p-2 border-b border-[var(--border-subtle)]">
                    <div className="relative">
                      <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2" />
                      <input
                        ref={searchRef}
                        type="text"
                        value={modelQuery}
                        onChange={(e) => setModelQuery(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Escape') {
                            setMenuOpen(false)
                            textareaRef.current?.focus()
                          } else if (e.key === 'Enter' && filteredModels.length > 0) {
                            e.preventDefault()
                            handleSelect(filteredModels[0].id, filteredModels[0].label)
                          }
                        }}
                        placeholder="Filter models..."
                        className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-[var(--bg-canvas)] text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
                      />
                    </div>
                  </div>

                  <div className="overflow-y-auto p-1.5 space-y-0.5">
                    {!modelQuery.trim() && (
                      <button
                        type="button"
                        onClick={() => handleSelect('', 'Default model')}
                        className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-xs transition-colors ${
                          !selectedModel
                            ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                            : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
                        }`}
                      >
                        <div>
                          <div>Default model</div>
                          <div className="text-[10px] text-[var(--text-muted)]">Use CLI default</div>
                        </div>
                        {!selectedModel && <Check className="w-3.5 h-3.5 text-[#d97757] shrink-0" />}
                      </button>
                    )}

                    {filteredModels.length === 0 ? (
                      <div className="py-4 px-2 text-center text-xs text-[var(--text-muted)] space-y-2">
                        {modelsLoading ? (
                          <div>Loading models...</div>
                        ) : modelsError ? (
                          <>
                            <div className="text-red-500 break-words">{modelsError}</div>
                            {onRefreshModels && (
                              <button
                                type="button"
                                onClick={onRefreshModels}
                                className="px-2.5 py-1 rounded-md border border-[var(--border-subtle)] text-[var(--text-primary)] hover:bg-[var(--bg-surface-hover)]"
                              >
                                Retry
                              </button>
                            )}
                          </>
                        ) : models.length === 0 ? (
                          <>
                            <div>No models loaded.</div>
                            {onRefreshModels && (
                              <button
                                type="button"
                                onClick={onRefreshModels}
                                className="px-2.5 py-1 rounded-md border border-[var(--border-subtle)] text-[var(--text-primary)] hover:bg-[var(--bg-surface-hover)]"
                              >
                                Reload models
                              </button>
                            )}
                          </>
                        ) : (
                          <div>No matching models.</div>
                        )}
                      </div>
                    ) : (
                      filteredModels.map((m) => {
                        const isSelected = selectedModel === m.id
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => handleSelect(m.id, m.label)}
                            className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs transition-colors ${
                              isSelected
                                ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
                            }`}
                          >
                            <span className="truncate">{m.label}</span>
                            {isSelected && <Check className="w-3.5 h-3.5 text-[#d97757] shrink-0" />}
                          </button>
                        )
                      })
                    )}
                  </div>
                </div>
              )}
            </div>

            {showCwd && onCwdChange && (
              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-secondary)] rounded-lg px-2 py-1 transition-colors">
                <Folder className="w-3.5 h-3.5 shrink-0" />
                <input
                  type="text"
                  value={cwd ?? ''}
                  onChange={(e) => onCwdChange(e.target.value)}
                  placeholder="~"
                  title="Working directory"
                  className="bg-transparent focus:outline-none font-mono text-[11px] w-32 sm:w-44 text-[var(--text-secondary)]"
                />
              </label>
            )}
          </div>

          {isRunning ? (
            <button
              type="button"
              onClick={onStop}
              title="Stop"
              className="w-8 h-8 rounded-xl bg-red-500/15 hover:bg-red-500/25 text-red-500 flex items-center justify-center transition-colors shrink-0"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSubmit}
              disabled={disabled || !value.trim()}
              title="Send"
              className="w-8 h-8 rounded-xl bg-[#d97757] hover:bg-[#c76444] disabled:opacity-25 disabled:hover:bg-[#d97757] text-white flex items-center justify-center transition-colors shrink-0"
            >
              <ArrowUp className="w-4 h-4 stroke-[2.2]" />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
