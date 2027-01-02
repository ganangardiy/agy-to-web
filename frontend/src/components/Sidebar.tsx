import React, { useMemo, useState } from 'react'
import {
  Plus,
  Search,
  PanelLeftClose,
  Activity,
  Sun,
  Moon,
  LogOut,
  Trash2,
  Check,
  X,
  Loader2,
  Folder,
  FolderOpen,
  FolderInput,
  FolderPlus,
  Pencil,
  Layers,
} from 'lucide-react'
import type { SessionInfo, Workspace } from '../types'

interface SidebarProps {
  appTitle: string
  sessions: SessionInfo[]
  workspaces: Workspace[]
  assignments: Record<string, string>
  selectedWorkspaceId: string | null
  activeId: string | null
  isNewChat: boolean
  loading: boolean
  wsConnected: boolean
  darkMode: boolean
  authEnabled: boolean
  onSelectWorkspace: (id: string | null) => void
  onCreateWorkspace: (name: string, cwd: string) => Promise<void>
  onUpdateWorkspace: (id: string, name: string, cwd: string) => Promise<void>
  onDeleteWorkspace: (id: string) => Promise<void>
  onAssignWorkspace: (conversationId: string, workspaceId: string | null) => Promise<void>
  onSelectSession: (id: string) => void
  onDeleteSession: (id: string) => Promise<void>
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
  appTitle,
  sessions,
  workspaces,
  assignments,
  selectedWorkspaceId,
  activeId,
  isNewChat,
  loading,
  wsConnected,
  darkMode,
  authEnabled,
  onSelectWorkspace,
  onCreateWorkspace,
  onUpdateWorkspace,
  onDeleteWorkspace,
  onAssignWorkspace,
  onSelectSession,
  onDeleteSession,
  onNewChat,
  onOpenStatus,
  onToggleTheme,
  onLogout,
  onCloseMobile,
  onCollapseDesktop,
}) => {
  const [query, setQuery] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [movingSessionId, setMovingSessionId] = useState<string | null>(null)

  const [creatingWs, setCreatingWs] = useState(false)
  const [newWsName, setNewWsName] = useState('')
  const [newWsCwd, setNewWsCwd] = useState('')
  const [savingWs, setSavingWs] = useState(false)

  const [editingWsId, setEditingWsId] = useState<string | null>(null)
  const [editWsName, setEditWsName] = useState('')
  const [editWsCwd, setEditWsCwd] = useState('')

  const handleConfirmDelete = async (id: string) => {
    setDeletingId(id)
    try {
      await onDeleteSession(id)
    } finally {
      setDeletingId(null)
      setConfirmDeleteId(null)
    }
  }

  const handleCreateWsSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newWsName.trim() || savingWs) return
    setSavingWs(true)
    try {
      await onCreateWorkspace(newWsName.trim(), newWsCwd.trim())
      setNewWsName('')
      setNewWsCwd('')
      setCreatingWs(false)
    } finally {
      setSavingWs(false)
    }
  }

  const handleEditWsSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editingWsId || !editWsName.trim() || savingWs) return
    setSavingWs(true)
    try {
      await onUpdateWorkspace(editingWsId, editWsName.trim(), editWsCwd.trim())
      setEditingWsId(null)
    } finally {
      setSavingWs(false)
    }
  }

  const workspaceMap = useMemo(() => {
    const map = new Map<string, Workspace>()
    for (const w of workspaces) map.set(w.id, w)
    return map
  }, [workspaces])

  const workspaceCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const s of sessions) {
      const wid = assignments[s.id]
      if (wid) counts[wid] = (counts[wid] || 0) + 1
    }
    return counts
  }, [sessions, assignments])

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase()
    const byWs = selectedWorkspaceId
      ? sessions.filter((s) => assignments[s.id] === selectedWorkspaceId)
      : sessions
    const filtered = q
      ? byWs.filter(
          (s) =>
            s.title.toLowerCase().includes(q) ||
            s.id.toLowerCase().includes(q),
        )
      : byWs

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
  }, [sessions, assignments, selectedWorkspaceId, query])

  const runningCount = sessions.filter((s) => s.is_running).length

  return (
    <aside className="h-full w-[264px] flex flex-col bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] select-none">
      {/* Top Bar */}
      <div className="flex items-center justify-between px-3.5 pt-3.5 pb-2">
        <button
          type="button"
          onClick={onNewChat}
          className="font-serif text-[17px] font-medium tracking-tight text-[var(--text-primary)] hover:opacity-80 transition-opacity pl-1 truncate"
          title={appTitle}
        >
          {appTitle}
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

      {/* New Session */}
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
          <span>New session</span>
        </button>
      </div>

      {/* Subtle Search */}
      <div className="px-2.5 pb-2">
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

      {/* Workspaces (Folders) */}
      <div className="px-2 pb-2 border-b border-[var(--border-subtle)]/70">
        <div className="flex items-center justify-between px-2.5 py-1">
          <span className="text-[11px] font-medium text-[var(--text-muted)]">Workspaces</span>
          <button
            type="button"
            onClick={() => {
              setCreatingWs((v) => !v)
              setEditingWsId(null)
            }}
            title="New workspace"
            className="p-1 rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
          >
            <FolderPlus className="w-3.5 h-3.5" />
          </button>
        </div>

        {creatingWs && (
          <form onSubmit={handleCreateWsSubmit} className="px-1.5 pb-2 space-y-1.5">
            <input
              type="text"
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
              placeholder="Workspace name"
              autoFocus
              className="w-full px-2.5 py-1.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-xs focus:outline-none focus:border-[#d97757]"
            />
            <input
              type="text"
              value={newWsCwd}
              onChange={(e) => setNewWsCwd(e.target.value)}
              placeholder="Default path (optional, e.g. ~/proj)"
              className="w-full px-2.5 py-1 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[11px] font-mono focus:outline-none focus:border-[#d97757]"
            />
            <div className="flex items-center justify-end gap-1">
              <button
                type="button"
                onClick={() => setCreatingWs(false)}
                className="px-2 py-1 rounded-md text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingWs || !newWsName.trim()}
                className="px-2.5 py-1 rounded-md text-[11px] font-medium bg-[#d97757] text-white hover:bg-[#c76444] disabled:opacity-50"
              >
                Create
              </button>
            </div>
          </form>
        )}

        <div className="space-y-0.5 max-h-40 overflow-y-auto">
          <button
            type="button"
            onClick={() => onSelectWorkspace(null)}
            className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs transition-colors ${
              selectedWorkspaceId === null
                ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
            }`}
          >
            <span className="inline-flex items-center gap-2 min-w-0">
              <Layers className="w-3.5 h-3.5 shrink-0 opacity-70" />
              <span className="truncate">All sessions</span>
            </span>
            <span className="text-[10px] text-[var(--text-muted)]">{sessions.length}</span>
          </button>

          {workspaces.map((ws) => {
            const isSelected = selectedWorkspaceId === ws.id
            const count = workspaceCounts[ws.id] || 0

            if (editingWsId === ws.id) {
              return (
                <form key={ws.id} onSubmit={handleEditWsSubmit} className="px-1.5 py-1 space-y-1.5">
                  <input
                    type="text"
                    value={editWsName}
                    onChange={(e) => setEditWsName(e.target.value)}
                    autoFocus
                    className="w-full px-2 py-1 rounded-md bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-xs focus:outline-none focus:border-[#d97757]"
                  />
                  <input
                    type="text"
                    value={editWsCwd}
                    onChange={(e) => setEditWsCwd(e.target.value)}
                    placeholder="Default path (optional)"
                    className="w-full px-2 py-1 rounded-md bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[11px] font-mono focus:outline-none focus:border-[#d97757]"
                  />
                  <div className="flex justify-end gap-1">
                    <button
                      type="button"
                      onClick={() => setEditingWsId(null)}
                      className="px-2 py-0.5 rounded text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)]"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={savingWs || !editWsName.trim()}
                      className="px-2 py-0.5 rounded text-[11px] font-medium bg-[#d97757] text-white"
                    >
                      Save
                    </button>
                  </div>
                </form>
              )
            }

            return (
              <div
                key={ws.id}
                className={`group flex items-center gap-1 rounded-lg transition-colors ${
                  isSelected
                    ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectWorkspace(isSelected ? null : ws.id)}
                  title={ws.cwd ? `${ws.name} (${ws.cwd})` : ws.name}
                  className="flex-1 min-w-0 flex items-center justify-between gap-2 px-2.5 py-1.5 text-xs text-left"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    {isSelected ? (
                      <FolderOpen className="w-3.5 h-3.5 shrink-0 text-[#d97757]" />
                    ) : (
                      <Folder className="w-3.5 h-3.5 shrink-0 opacity-70" />
                    )}
                    <span className="truncate">{ws.name}</span>
                  </span>
                  <span className="text-[10px] text-[var(--text-muted)] group-hover:hidden">
                    {count}
                  </span>
                </button>
                <div className="hidden group-hover:flex items-center gap-0.5 pr-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingWsId(ws.id)
                      setEditWsName(ws.name)
                      setEditWsCwd(ws.cwd || '')
                    }}
                    title="Edit workspace"
                    className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  >
                    <Pencil className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void onDeleteWorkspace(ws.id)}
                    title="Delete workspace (keeps sessions)"
                    className="p-1 rounded text-[var(--text-muted)] hover:text-red-500"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto px-2 py-2 space-y-5">
        {grouped.length === 0 ? (
          <div className="text-center py-10 px-3 text-xs text-[var(--text-muted)]">
            {loading
              ? 'Loading...'
              : selectedWorkspaceId
                ? 'No sessions in this workspace.'
                : 'No sessions found.'}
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
                  const isConfirming = confirmDeleteId === session.id
                  const isDeleting = deletingId === session.id
                  const isMoving = movingSessionId === session.id
                  const assignedWsId = assignments[session.id] || null
                  const assignedWs = assignedWsId ? workspaceMap.get(assignedWsId) : null

                  if (isConfirming) {
                    return (
                      <div
                        key={session.id}
                        className="flex items-center justify-between gap-1.5 px-2.5 py-1.5 rounded-lg bg-red-500/10 text-xs"
                      >
                        <span className="text-red-600 dark:text-red-400 truncate font-medium">
                          Delete chat?
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={isDeleting}
                            onClick={() => void handleConfirmDelete(session.id)}
                            title="Confirm delete"
                            className="p-1 rounded bg-red-500 text-white hover:bg-red-600 disabled:opacity-50"
                          >
                            {isDeleting ? (
                              <Loader2 className="w-3 h-3 animate-spin" />
                            ) : (
                              <Check className="w-3 h-3" />
                            )}
                          </button>
                          <button
                            type="button"
                            disabled={isDeleting}
                            onClick={() => setConfirmDeleteId(null)}
                            title="Cancel"
                            className="p-1 rounded text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)]"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    )
                  }

                  return (
                    <div key={session.id}>
                      <div
                        className={`group flex items-center gap-0.5 rounded-lg transition-colors ${
                          isActive
                            ? 'bg-[var(--bg-surface-hover)] text-[var(--text-primary)] font-medium'
                            : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => {
                            setConfirmDeleteId(null)
                            setMovingSessionId(null)
                            onSelectSession(session.id)
                            onCloseMobile()
                          }}
                          title={`${session.title}${assignedWs ? ` [${assignedWs.name}]` : ''} · ${session.modified}`}
                          className="flex-1 min-w-0 flex items-center gap-2 px-2.5 py-1.5 text-left text-[13px] leading-snug"
                        >
                          {session.is_running && (
                            <span className="w-1.5 h-1.5 rounded-full bg-[#d97757] animate-pulse shrink-0" />
                          )}
                          <span className="truncate flex-1">{session.title}</span>
                          {!selectedWorkspaceId && assignedWs && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-canvas)] text-[var(--text-muted)] truncate max-w-[68px] shrink-0 group-hover:hidden">
                              {assignedWs.name}
                            </span>
                          )}
                        </button>

                        {workspaces.length > 0 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              setConfirmDeleteId(null)
                              setMovingSessionId(isMoving ? null : session.id)
                            }}
                            title="Move to workspace"
                            className={`p-1 rounded-md text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-hover)] transition-opacity shrink-0 ${
                              isMoving || isActive ? 'opacity-70 hover:opacity-100' : 'opacity-0 group-hover:opacity-100'
                            }`}
                          >
                            <FolderInput className="w-3.5 h-3.5" />
                          </button>
                        )}

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            setMovingSessionId(null)
                            setConfirmDeleteId(session.id)
                          }}
                          title="Delete session"
                          className={`mr-1 p-1 rounded-md text-[var(--text-muted)] hover:text-red-500 hover:bg-red-500/10 transition-opacity shrink-0 ${
                            isActive ? 'opacity-60 hover:opacity-100' : 'opacity-0 group-hover:opacity-100'
                          }`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      {isMoving && (
                        <div className="mx-2 my-1 p-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-0.5 text-xs">
                          <button
                            type="button"
                            onClick={() => {
                              void onAssignWorkspace(session.id, null)
                              setMovingSessionId(null)
                            }}
                            className={`w-full flex items-center justify-between px-2 py-1 rounded text-left hover:bg-[var(--bg-surface-hover)] ${
                              !assignedWsId ? 'font-medium text-[var(--text-primary)]' : 'text-[var(--text-secondary)]'
                            }`}
                          >
                            <span>No workspace</span>
                            {!assignedWsId && <Check className="w-3 h-3 text-[#d97757]" />}
                          </button>
                          {workspaces.map((ws) => (
                            <button
                              key={ws.id}
                              type="button"
                              onClick={() => {
                                void onAssignWorkspace(session.id, ws.id)
                                setMovingSessionId(null)
                              }}
                              className={`w-full flex items-center justify-between px-2 py-1 rounded text-left hover:bg-[var(--bg-surface-hover)] ${
                                assignedWsId === ws.id
                                  ? 'font-medium text-[var(--text-primary)]'
                                  : 'text-[var(--text-secondary)]'
                              }`}
                            >
                              <span className="inline-flex items-center gap-1.5 truncate">
                                <Folder className="w-3 h-3 shrink-0 opacity-70" />
                                <span className="truncate">{ws.name}</span>
                              </span>
                              {assignedWsId === ws.id && <Check className="w-3 h-3 text-[#d97757] shrink-0" />}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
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
