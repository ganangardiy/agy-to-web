import React, { useMemo, useState } from 'react'
import {
  Plus,
  Search,
  PanelLeftClose,
  Activity,
  Sun,
  Moon,
  LogOut,
} from 'lucide-react'
import type { SessionInfo } from '../types'

interface SidebarProps {
  sessions: SessionInfo[]
  activeId: string | null
  isNewChat: boolean
  loading: boolean
  wsConnected: boolean
  darkMode: boolean
  authEnabled: boolean
  onSelectSession: (id: string) => void
  onNewChat: () => void
  onRefresh: () => void
  onOpenStatus: () => void
  onToggleTheme: () => void
  onLogout: () => void
  onCloseMobile: () => void
  onCollapseDesktop: () => void
}

function getDateGroup(modified: string): string {
  const datePart = modified.slice(0, 10)
  const parsed = new Date(`${datePart}T00:00:00`)
  if (Number.isNaN(parsed.getTime())) return 'Other'
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const diffDays = Math.floor((today.getTime() - parsed.getTime()) / 86400000)
  if (diffDays <= 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  if (diffDays <= 7) return 'Previous 7 Days'
  return 'Older'
}

export const Sidebar: React.FC<SidebarProps> = ({
  sessions,
  activeId,
  isNewChat,
  loading,
  wsConnected,
  darkMode,
  authEnabled,
  onSelectSession,
  onNewChat,
  onOpenStatus,
  onToggleTheme,
  onLogout,
  onCloseMobile,
  onCollapseDesktop,
}) => {
  const [query, setQuery] = useState('')

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase()
    const filtered = q
      ? sessions.filter(
          (s) =>
            s.title.toLowerCase().includes(q) ||
            s.id.toLowerCase().includes(q),
        )
      : sessions

    const groups: { label: string; items: SessionInfo[] }[] = []
    const map = new Map<string, SessionInfo[]>()
    for (const s of filtered) {
      const label = getDateGroup(s.modified)
      let bucket = map.get(label)
      if (!bucket) {
        bucket = []
        map.set(label, bucket)
        groups.push({ label, items: bucket })
      }
      bucket.push(s)
    }
    return groups
  }, [sessions, query])

  const runningCount = sessions.filter((s) => s.is_running).length

  return (
    <aside className="h-full w-[264px] flex flex-col bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] select-none">
      {/* Top Bar */}
      <div className="flex items-center justify-between px-3.5 pt-3.5 pb-2">
        <button
          type="button"
          onClick={onNewChat}
          className="font-serif text-[17px] font-medium tracking-tight text-[var(--text-primary)] hover:opacity-80 transition-opacity pl-1"
        >
          Agy to Web
        </button>

        <button
          type="button"
          onClick={() => {
            onCollapseDesktop()
            onCloseMobile()
          }}
          title="Close sidebar"
          className="p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
        >
          <PanelLeftClose className="w-4 h-4" />
        </button>
      </div>

      {/* New Chat */}
      <div className="px-2.5 pt-1 pb-1.5">
        <button
          type="button"
          onClick={() => {
            onNewChat()
            onCloseMobile()
          }}
          className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13.5px] font-medium transition-colors ${
            isNewChat
              ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)]'
              : 'text-[var(--text-primary)] hover:bg-[var(--bg-surface-hover)]'
          }`}
        >
          <span className="w-5 h-5 rounded-full bg-[#d97757] text-white flex items-center justify-center shrink-0">
            <Plus className="w-3.5 h-3.5 stroke-[2.5]" />
          </span>
          <span>New chat</span>
        </button>
      </div>

      {/* Subtle Search */}
      <div className="px-2.5 pb-2.5">
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search chats..."
            className="w-full pl-8 pr-2.5 py-1.5 rounded-lg bg-[var(--bg-surface-hover)] text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-1 focus:ring-[#d97757]/50 transition-all"
          />
        </div>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto px-2 py-1 space-y-5">
        {grouped.length === 0 ? (
          <div className="text-center py-10 px-3 text-xs text-[var(--text-muted)]">
            {loading ? 'Loading...' : 'No sessions found.'}
          </div>
        ) : (
          grouped.map((group) => (
            <div key={group.label}>
              <div className="px-2.5 pb-1.5 text-[11px] font-medium text-[var(--text-muted)]">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((session) => {
                  const isActive = !isNewChat && activeId === session.id
                  return (
                    <button
                      key={session.id}
                      type="button"
                      onClick={() => {
                        onSelectSession(session.id)
                        onCloseMobile()
                      }}
                      title={`${session.title} · ${session.modified}`}
                      className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-[13px] leading-snug transition-colors ${
                        isActive
                          ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                          : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      {session.is_running && (
                        <span className="w-1.5 h-1.5 rounded-full bg-[#d97757] animate-pulse shrink-0" />
                      )}
                      <span className="truncate flex-1">{session.title}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Minimal Footer */}
      <div className="border-t border-[var(--border-subtle)] px-2.5 py-2 flex items-center justify-between">
        <button
          type="button"
          onClick={onOpenStatus}
          title="Server status & quota"
          className="inline-flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
        >
          <span
            className={`w-1.5 h-1.5 rounded-full ${wsConnected ? 'bg-emerald-500' : 'bg-amber-500 animate-pulse'}`}
          />
          <Activity className="w-3.5 h-3.5" />
          <span>{runningCount > 0 ? `${runningCount} active` : 'Status'}</span>
        </button>

        <div className="flex items-center gap-0.5">
          <button
            type="button"
            onClick={onToggleTheme}
            title={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
            className="p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
          >
            {darkMode ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>

          {authEnabled && (
            <button
              type="button"
              onClick={onLogout}
              title="Sign out"
              className="p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-red-500/10 hover:text-red-500 transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>
    </aside>
  )
}
