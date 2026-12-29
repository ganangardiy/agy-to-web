import React, { useEffect, useState } from 'react'
import { X, FileText, Image as ImageIcon, File, ArrowLeft, RefreshCw } from 'lucide-react'
import type { ArtifactItem } from '../types'
import { api } from '../api/client'
import { MarkdownRenderer } from './MarkdownRenderer'

interface ArtifactsDrawerProps {
  open: boolean
  conversationId: string | null
  artifacts: ArtifactItem[]
  onRefresh: () => void
  onClose: () => void
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export const ArtifactsDrawer: React.FC<ArtifactsDrawerProps> = ({
  open,
  conversationId,
  artifacts,
  onRefresh,
  onClose,
}) => {
  const [selected, setSelected] = useState<ArtifactItem | null>(null)
  const [textContent, setTextContent] = useState<string>('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setSelected(null)
    setTextContent('')
    setError('')
  }, [conversationId])

  const openItem = async (item: ArtifactItem) => {
    if (!conversationId) return
    setSelected(item)
    setError('')
    if (item.kind === 'text') {
      setLoading(true)
      try {
        const txt = await api.getArtifactText(conversationId, item.path)
        setTextContent(txt)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load file')
      } finally {
        setLoading(false)
      }
    }
  }

  if (!open) return null

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/40 backdrop-blur-[1px]" onClick={onClose}>
      <div
        className="w-full max-w-xl h-full bg-[var(--bg-canvas)] border-l border-[var(--border-subtle)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-subtle)]">
          <div className="flex items-center gap-2 min-w-0">
            {selected && (
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-1 rounded-lg hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]"
              >
                <ArrowLeft className="w-4 h-4" />
              </button>
            )}
            <h2 className="text-sm font-semibold truncate">
              {selected ? selected.name : `Artifacts (${artifacts.length})`}
            </h2>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={onRefresh}
              title="Refresh artifacts"
              className="p-1.5 rounded-lg hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {!selected ? (
            artifacts.length === 0 ? (
              <div className="text-center py-14 text-sm text-[var(--text-muted)]">
                No artifacts in this session yet.
              </div>
            ) : (
              <div className="space-y-1.5">
                {artifacts.map((item) => (
                  <button
                    key={item.path}
                    type="button"
                    onClick={() => openItem(item)}
                    className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-hover)] text-left transition-colors"
                  >
                    {item.kind === 'image' ? (
                      <ImageIcon className="w-4 h-4 text-[#d97757] shrink-0" />
                    ) : item.kind === 'text' ? (
                      <FileText className="w-4 h-4 text-[#d97757] shrink-0" />
                    ) : (
                      <File className="w-4 h-4 text-[var(--text-muted)] shrink-0" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium truncate">{item.name}</div>
                      <div className="text-[11px] text-[var(--text-muted)] font-mono truncate">
                        {item.path} · {formatBytes(item.size)}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )
          ) : loading ? (
            <div className="text-sm text-[var(--text-muted)] py-10 text-center">Loading...</div>
          ) : error ? (
            <div className="text-sm text-red-400">{error}</div>
          ) : selected.kind === 'image' && conversationId ? (
            <img
              src={api.artifactFileUrl(conversationId, selected.path)}
              alt={selected.name}
              className="max-w-full rounded-xl border border-[var(--border-subtle)]"
            />
          ) : selected.name.endsWith('.md') ? (
            <MarkdownRenderer content={textContent} />
          ) : (
            <pre className="p-3.5 rounded-xl bg-[var(--code-bg)] text-[#ecebe6] text-xs font-mono overflow-x-auto whitespace-pre-wrap">
              {textContent}
            </pre>
          )}
        </div>
      </div>
    </div>
  )
}
