import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  PanelLeftOpen,
  FileCode2,
  RefreshCw,
  Copy,
  Check,
  Sparkles,
  Loader2,
  AlertCircle,
  Plus,
  Download,
  X,
  RotateCw,
  Zap,
} from 'lucide-react'
import { api, buildWsUrl } from './api/client'
import type {
  ArtifactItem,
  AuthState,
  ChatMessage,
  LiveSnapshot,
  ModelInfo,
  SessionInfo,
  UpdateStatus,
  Workspace,
  WsEvent,
} from './types'
import { LoginScreen } from './components/LoginScreen'
import { OnboardingWizard } from './components/OnboardingWizard'
import { Sidebar } from './components/Sidebar'
import { MessageBubble, LiveAssistantBubble } from './components/MessageBubble'
import { Composer } from './components/Composer'
import { ArtifactsDrawer } from './components/ArtifactsDrawer'
import { StatusDrawer } from './components/StatusDrawer'

function getInitialConvFromHash(): string | null {
  const match = /^#conv=([0-9a-fA-F-]+)$/.exec(window.location.hash)
  return match ? match[1] : null
}

function draftKey(convId: string | null): string {
  return `agy_web_draft:${convId || '__new__'}`
}

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null)
  const [sessions, setSessions] = useState<SessionInfo[]>([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [assignments, setAssignments] = useState<Record<string, string>>({})
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string | null>(
    () => localStorage.getItem('agy_web_workspace') || null,
  )

  const [activeId, setActiveId] = useState<string | null>(getInitialConvFromHash)
  const [isNewChat, setIsNewChat] = useState<boolean>(() => !getInitialConvFromHash())

  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [messagesLoading, setMessagesLoading] = useState(false)
  const [loadingOlder, setLoadingOlder] = useState(false)

  const [runningMap, setRunningMap] = useState<Record<string, boolean>>({})
  const [liveSnapshots, setLiveSnapshots] = useState<Record<string, LiveSnapshot | null>>({})
  const [turnError, setTurnError] = useState<string>('')
  const [restartingServer, setRestartingServer] = useState<boolean>(false)
  const [submitting, setSubmitting] = useState(false)

  const [draft, setDraft] = useState<string>(() => localStorage.getItem(draftKey(getInitialConvFromHash())) || '')
  const [newChatCwd, setNewChatCwd] = useState<string>('~')
  const [models, setModels] = useState<ModelInfo[]>([])
  const [modelsLoading, setModelsLoading] = useState<boolean>(false)
  const [modelsError, setModelsError] = useState<string>('')
  const [selectedModel, setSelectedModel] = useState<string>(() => localStorage.getItem('agy_web_model') || '')

  const [artifacts, setArtifacts] = useState<ArtifactItem[]>([])
  const [artifactsOpen, setArtifactsOpen] = useState(false)
  const [statusOpen, setStatusOpen] = useState(false)

  const [updateInfo, setUpdateInfo] = useState<UpdateStatus | null>(null)
  const [dismissedUpdateCommit, setDismissedUpdateCommit] = useState<string>(
    () => sessionStorage.getItem('agy_web_dismissed_update') || '',
  )
  const [updatingFromPopup, setUpdatingFromPopup] = useState(false)
  const [updatePopupError, setUpdatePopupError] = useState('')

  const [agyServer, setAgyServer] = useState<{
    known: boolean
    running: boolean
    recovering: boolean
    reason: string
  }>({ known: false, running: true, recovering: false, reason: '' })

  const [desktopSidebarOpen, setDesktopSidebarOpen] = useState(true)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [copiedId, setCopiedId] = useState(false)

  const [darkMode, setDarkMode] = useState<boolean>(() => {
    const saved = localStorage.getItem('agy_web_theme_v2')
    return saved ? saved === 'dark' : false
  })

  const activeIdRef = useRef<string | null>(activeId)
  activeIdRef.current = activeId
  const bottomRef = useRef<HTMLDivElement | null>(null)
  const chatScrollRef = useRef<HTMLDivElement | null>(null)
  const shouldAutoScrollRef = useRef(true)

  // Apply theme class
  useEffect(() => {
    const root = document.documentElement
    if (darkMode) {
      root.classList.add('dark')
    } else {
      root.classList.remove('dark')
    }
    localStorage.setItem('agy_web_theme_v2', darkMode ? 'dark' : 'light')
  }, [darkMode])

  // Persist draft per session
  useEffect(() => {
    const key = draftKey(isNewChat ? null : activeId)
    if (draft) {
      localStorage.setItem(key, draft)
    } else {
      localStorage.removeItem(key)
    }
  }, [draft, activeId, isNewChat])

  const loadAuth = useCallback(async () => {
    try {
      const data = await api.authMe()
      setAuth(data)
      if (data.default_cwd) {
        setNewChatCwd(data.default_cwd)
      }
    } catch {
      setAuth({ authenticated: false, auth_enabled: true, default_cwd: '~' })
    }
  }, [])

  useEffect(() => {
    void loadAuth()
  }, [loadAuth])

  const fetchWorkspaces = useCallback(async () => {
    try {
      const data = await api.listWorkspaces()
      setWorkspaces(data.workspaces)
      setAssignments(data.assignments)
    } catch {
      // ignore
    }
  }, [])

  const fetchSessions = useCallback(async () => {
    setSessionsLoading(true)
    try {
      const data = await api.listSessions()
      setSessions(data.sessions)
      const nextRunning: Record<string, boolean> = {}
      for (const id of data.running_ids) {
        nextRunning[id] = true
      }
      setRunningMap(nextRunning)
    } catch (err) {
      console.error('Failed to fetch sessions', err)
    } finally {
      setSessionsLoading(false)
    }
  }, [])

  const fetchArtifacts = useCallback(async (convId: string) => {
    try {
      const data = await api.listArtifacts(convId)
      setArtifacts(data.artifacts)
    } catch {
      setArtifacts([])
    }
  }, [])

  const fetchMessages = useCallback(async (convId: string) => {
    setMessagesLoading(true)
    setTurnError('')
    try {
      const data = await api.getMessages(convId)
      if (activeIdRef.current !== convId) return
      setMessages((prev) => {
        if (data.messages.length === 0 && data.is_running && prev.length > 0) {
          return prev
        }
        return data.messages
      })
      setHasMore(data.has_more)
      setRunningMap((prev) => ({ ...prev, [convId]: data.is_running }))
      if (data.live_snapshot) {
        setLiveSnapshots((prev) => ({ ...prev, [convId]: data.live_snapshot }))
      }
      shouldAutoScrollRef.current = true
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to load history')
    } finally {
      setMessagesLoading(false)
    }
  }, [])

  const fetchModels = useCallback(async (refresh = false) => {
    setModelsLoading(true)
    setModelsError('')
    try {
      const res = await api.listModels(refresh)
      setModels(res.models)
    } catch (err) {
      setModelsError(err instanceof Error ? err.message : 'Failed to load models')
    } finally {
      setModelsLoading(false)
    }
  }, [])

  // Initial load once authenticated (defer models & update check so initial paint is instant)
  useEffect(() => {
    if (!auth?.authenticated) return
    void fetchSessions()
    void fetchWorkspaces()
    const modelTimer = window.setTimeout(() => {
      void fetchModels(false)
    }, 1200)
    const checkForUpdates = () => {
      void api
        .getUpdateStatus(true)
        .then((res) => {
          if (res.is_git_repo && res.update_available) {
            setUpdateInfo(res)
          } else {
            setUpdateInfo(null)
          }
        })
        .catch(() => {})
    }
    const updateTimer = window.setTimeout(checkForUpdates, 2500)
    const updateInterval = window.setInterval(checkForUpdates, 30 * 60 * 1000)
    return () => {
      clearTimeout(modelTimer)
      clearTimeout(updateTimer)
      clearInterval(updateInterval)
    }
  }, [auth?.authenticated, fetchSessions, fetchWorkspaces, fetchModels])

  useEffect(() => {
    if (selectedModel) {
      localStorage.setItem('agy_web_model', selectedModel)
    } else {
      localStorage.removeItem('agy_web_model')
    }
  }, [selectedModel])

  // Load messages + artifacts when activeId changes
  useEffect(() => {
    if (!auth?.authenticated || isNewChat || !activeId) return
    window.history.replaceState(null, '', `#conv=${activeId}`)
    void fetchMessages(activeId)
    void fetchArtifacts(activeId)
  }, [auth?.authenticated, activeId, isNewChat, fetchMessages, fetchArtifacts])

  // WebSocket live connection with auto-reconnect
  useEffect(() => {
    if (!auth?.authenticated) return

    let ws: WebSocket | null = null
    let reconnectTimer: number | null = null
    let pingTimer: number | null = null
    let sessionRefreshTimer: number | null = null
    let closedByEffect = false

    const scheduleSessionsRefresh = () => {
      if (sessionRefreshTimer !== null) return
      sessionRefreshTimer = window.setTimeout(() => {
        sessionRefreshTimer = null
        void fetchSessions()
      }, 300)
    }

    const connect = () => {
      if (closedByEffect) return
      ws = new WebSocket(buildWsUrl())

      ws.onopen = () => {
        setWsConnected(true)
        pingTimer = window.setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send('ping')
          }
        }, 25000)
      }

      ws.onmessage = (ev) => {
        let event: WsEvent
        try {
          event = JSON.parse(ev.data)
        } catch {
          return
        }

        if (event.type === 'connected') {
          const map: Record<string, boolean> = {}
          for (const id of event.running_ids) map[id] = true
          setRunningMap(map)
          if (typeof event.agy_server_running === 'boolean') {
            setAgyServer({
              known: true,
              running: event.agy_server_running,
              recovering: Boolean(event.agy_server_recovering),
              reason: event.agy_server_reason || '',
            })
          }
        } else if (event.type === 'server.status') {
          setAgyServer({
            known: true,
            running: event.running,
            recovering: event.recovering,
            reason: event.reason || '',
          })
          if (event.running) {
            setRestartingServer(false)
            setTurnError((prev) =>
              /agy server|shared server|unreachable|restart/i.test(prev) ? '' : prev,
            )
          }
        } else if (event.type === 'session.list_updated') {
          scheduleSessionsRefresh()
        } else if (event.type === 'workspaces.updated') {
          void fetchWorkspaces()
        } else if (event.type === 'turn.started') {
          const cid = event.conversation_id
          setRunningMap((prev) => ({ ...prev, [cid]: true }))
          setLiveSnapshots((prev) => ({
            ...prev,
            [cid]: { text: '', thinking: [], tool_calls: [], model: '', step_index: -1 },
          }))
          if (activeIdRef.current === cid) {
            setTurnError('')
            setMessages((prev) => {
              const alreadyAtEnd = prev[prev.length - 1]?.role === 'user' && prev[prev.length - 1]?.text === event.prompt
              if (alreadyAtEnd) return prev
              return [
                ...prev,
                {
                  id: `optimistic-${Date.now()}`,
                  role: 'user',
                  text: event.prompt,
                  step_index: (prev[prev.length - 1]?.step_index ?? 0) + 1,
                  created_at: new Date().toISOString(),
                  thinking: [],
                  tool_calls: [],
                },
              ]
            })
          }
        } else if (event.type === 'turn.update') {
          const cid = event.conversation_id
          setRunningMap((prev) => ({ ...prev, [cid]: true }))
          setLiveSnapshots((prev) => ({ ...prev, [cid]: event.snapshot }))
        } else if (event.type === 'turn.completed') {
          const cid = event.conversation_id
          setRunningMap((prev) => ({ ...prev, [cid]: false }))
          setLiveSnapshots((prev) => {
            const copy = { ...prev }
            delete copy[cid]
            return copy
          })
          if (activeIdRef.current === cid) {
            void fetchMessages(cid)
            void fetchArtifacts(cid)
          }
          if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
            new Notification('Agy to Web', {
              body: event.cancelled ? 'Turn stopped.' : 'Agy finished responding.',
            })
          }
        } else if (event.type === 'turn.error') {
          const cid = event.conversation_id
          setRunningMap((prev) => ({ ...prev, [cid]: false }))
          setLiveSnapshots((prev) => {
            const copy = { ...prev }
            delete copy[cid]
            return copy
          })
          if (activeIdRef.current === cid) {
            setTurnError(event.message)
          }
        }
      }

      ws.onclose = () => {
        setWsConnected(false)
        if (pingTimer !== null) clearInterval(pingTimer)
        if (!closedByEffect) {
          reconnectTimer = window.setTimeout(connect, 2500)
        }
      }

      ws.onerror = () => {
        ws?.close()
      }
    }

    connect()

    return () => {
      closedByEffect = true
      if (pingTimer !== null) clearInterval(pingTimer)
      if (reconnectTimer !== null) clearTimeout(reconnectTimer)
      if (sessionRefreshTimer !== null) clearTimeout(sessionRefreshTimer)
      ws?.close()
    }
  }, [auth?.authenticated, fetchSessions, fetchWorkspaces, fetchMessages, fetchArtifacts])

  // Auto-scroll chat to bottom when near bottom
  const activeSnapshot = activeId ? liveSnapshots[activeId] ?? null : null
  const activeIsRunning = Boolean(activeId && runningMap[activeId])

  useEffect(() => {
    if (shouldAutoScrollRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages.length, activeSnapshot?.text, activeSnapshot?.tool_calls?.length, activeIsRunning])

  const handleScroll = () => {
    const el = chatScrollRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    shouldAutoScrollRef.current = distanceFromBottom < 140
  }

  const handleSelectSession = (id: string) => {
    setIsNewChat(false)
    setActiveId(id)
    setDraft(localStorage.getItem(draftKey(id)) || '')
    setTurnError('')
  }

  const handleSelectWorkspace = (wsId: string | null) => {
    setSelectedWorkspaceId(wsId)
    if (wsId) {
      localStorage.setItem('agy_web_workspace', wsId)
      const ws = workspaces.find((w) => w.id === wsId)
      if (ws?.cwd) setNewChatCwd(ws.cwd)
    } else {
      localStorage.removeItem('agy_web_workspace')
      if (auth?.default_cwd) setNewChatCwd(auth.default_cwd)
    }
  }

  const handleCreateWorkspace = async (name: string, cwd: string) => {
    const res = await api.createWorkspace(name, cwd)
    setWorkspaces((prev) => [...prev, res.workspace])
    handleSelectWorkspace(res.workspace.id)
  }

  const handleUpdateWorkspace = async (id: string, name: string, cwd: string) => {
    const res = await api.updateWorkspace(id, { name, cwd })
    setWorkspaces((prev) => prev.map((w) => (w.id === id ? res.workspace : w)))
  }

  const handleDeleteWorkspace = async (id: string) => {
    await api.deleteWorkspace(id)
    setWorkspaces((prev) => prev.filter((w) => w.id !== id))
    setAssignments((prev) => {
      const next: Record<string, string> = {}
      for (const [cid, wid] of Object.entries(prev)) {
        if (wid !== id) next[cid] = wid
      }
      return next
    })
    if (selectedWorkspaceId === id) {
      handleSelectWorkspace(null)
    }
  }

  const handleAssignWorkspace = async (conversationId: string, workspaceId: string | null) => {
    await api.assignSessionWorkspace(conversationId, workspaceId)
    setAssignments((prev) => {
      const next = { ...prev }
      if (workspaceId) {
        next[conversationId] = workspaceId
      } else {
        delete next[conversationId]
      }
      return next
    })
  }

  const handleNewChat = () => {
    setIsNewChat(true)
    setActiveId(null)
    setMessages([])
    setHasMore(false)
    setArtifacts([])
    setTurnError('')
    setDraft(localStorage.getItem(draftKey(null)) || '')
    const ws = selectedWorkspaceId ? workspaces.find((w) => w.id === selectedWorkspaceId) : null
    if (ws?.cwd) {
      setNewChatCwd(ws.cwd)
    } else if (auth?.default_cwd) {
      setNewChatCwd(auth.default_cwd)
    }
    window.history.replaceState(null, '', '#')
  }

  const handleLoadOlder = async () => {
    if (!activeId || loadingOlder || messages.length === 0) return
    setLoadingOlder(true)
    try {
      const oldestStep = messages[0].step_index
      const data = await api.getMessages(activeId, { limit: 60, beforeStep: oldestStep })
      shouldAutoScrollRef.current = false
      setMessages((prev) => [...data.messages, ...prev])
      setHasMore(data.has_more)
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to load older messages')
    } finally {
      setLoadingOlder(false)
    }
  }

  const handleSend = async () => {
    const text = draft.trim()
    if (!text || submitting) return

    if ('Notification' in window && Notification.permission === 'default') {
      void Notification.requestPermission().catch(() => {})
    }

    setSubmitting(true)
    setTurnError('')
    shouldAutoScrollRef.current = true

    try {
      if (isNewChat || !activeId) {
        const res = await api.createSession(
          text,
          newChatCwd,
          selectedModel || undefined,
          selectedWorkspaceId || undefined,
        )
        setDraft('')
        localStorage.removeItem(draftKey(null))
        setIsNewChat(false)
        setActiveId(res.conversation_id)
        setRunningMap((prev) => ({ ...prev, [res.conversation_id]: true }))
        setMessages([
          {
            id: `optimistic-${Date.now()}`,
            role: 'user',
            text,
            step_index: 0,
            created_at: new Date().toISOString(),
            thinking: [],
            tool_calls: [],
          },
        ])
        void fetchSessions()
      } else {
        await api.sendMessage(activeId, text, undefined, selectedModel || undefined)
        setDraft('')
        localStorage.removeItem(draftKey(activeId))
      }
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to send message')
    } finally {
      setSubmitting(false)
    }
  }

  const handleServerControl = async (action: 'start' | 'restart' | 'force_restart') => {
    setRestartingServer(true)
    setAgyServer((prev) => ({
      ...prev,
      known: true,
      running: false,
      recovering: true,
      reason: `Running ${action}...`,
    }))
    try {
      const res = await api.controlServer(action)
      setAgyServer({
        known: true,
        running: res.ok,
        recovering: false,
        reason: res.output || '',
      })
      if (res.ok) {
        setTurnError('')
        void fetchSessions()
      } else {
        setTurnError(res.output || 'Failed to restart agy server.')
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to restart agy server.'
      setAgyServer((prev) => ({ ...prev, recovering: false, reason: msg }))
      setTurnError(msg)
    } finally {
      setRestartingServer(false)
    }
  }

  const handleForceRestartServer = () => handleServerControl('force_restart')

  const isServerError = /agy server|shared server|unreachable|restart/i.test(turnError)

  const handleStop = async () => {
    if (!activeId) return
    try {
      await api.stopSession(activeId)
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to stop turn')
    }
  }

  const handleAnswerQuestion = useCallback(
    async (prompt: string, optionIndices?: number[]) => {
      const cid = activeIdRef.current
      if (!cid) return
      setTurnError('')
      try {
        await api.answerQuestion(cid, prompt, optionIndices)
      } catch (err) {
        setTurnError(err instanceof Error ? err.message : 'Failed to submit answer')
      }
    },
    [],
  )

  const handleSendConfirmation = useCallback(async (text: string) => {
    const cid = activeIdRef.current
    if (!cid) return
    setTurnError('')
    try {
      await api.sendPtyInput(cid, text)
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to send confirmation')
    }
  }, [])

  const handleLogout = async () => {
    await api.logout()
    setAuth((prev) => (prev ? { ...prev, authenticated: false } : prev))
  }

  const handleDeleteSession = async (id: string) => {
    try {
      await api.deleteSession(id)
      localStorage.removeItem(draftKey(id))
      setSessions((prev) => prev.filter((s) => s.id !== id))
      if (activeIdRef.current === id) {
        handleNewChat()
      }
    } catch (err) {
      setTurnError(err instanceof Error ? err.message : 'Failed to delete session')
    }
  }

  const handleDismissUpdate = () => {
    if (updateInfo?.latest_commit) {
      sessionStorage.setItem('agy_web_dismissed_update', updateInfo.latest_commit)
      setDismissedUpdateCommit(updateInfo.latest_commit)
    }
    setUpdatePopupError('')
  }

  const handlePopupUpdate = async () => {
    setUpdatingFromPopup(true)
    setUpdatePopupError('')
    try {
      const res = await api.applyUpdate()
      if (!res.ok) {
        setUpdatePopupError(res.message || 'Update failed')
        setUpdatingFromPopup(false)
        return
      }
      if (res.restarting) {
        await new Promise((r) => setTimeout(r, 2500))
        for (let i = 0; i < 30; i++) {
          try {
            const r = await fetch('/api/auth/me', { credentials: 'include' })
            if (r.ok) {
              window.location.reload()
              return
            }
          } catch {
            // waiting for service restart
          }
          await new Promise((r) => setTimeout(r, 1000))
        }
      }
      setUpdatingFromPopup(false)
      setUpdateInfo(null)
    } catch (err) {
      setUpdatePopupError(err instanceof Error ? err.message : 'Update failed')
      setUpdatingFromPopup(false)
    }
  }

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeId) ?? null,
    [sessions, activeId],
  )

  const handleCopyConvId = async () => {
    if (!activeId) return
    try {
      await navigator.clipboard.writeText(activeId)
      setCopiedId(true)
      setTimeout(() => setCopiedId(false), 1500)
    } catch {
      // ignore
    }
  }

  const appTitle = auth?.hostname || 'Agy to Web'

  useEffect(() => {
    document.title = appTitle
  }, [appTitle])

  if (auth === null) {
    return (
      <div className="h-screen flex items-center justify-center bg-[var(--bg-canvas)] text-[var(--text-muted)] text-sm gap-2">
        <Loader2 className="w-4 h-4 animate-spin text-[#d97757]" />
        <span>Loading Agy to Web...</span>
      </div>
    )
  }

  if (auth.setup_required) {
    return <OnboardingWizard hostname={appTitle} onComplete={() => void loadAuth()} />
  }

  if (!auth.authenticated) {
    return <LoginScreen title={appTitle} onSuccess={() => void loadAuth()} />
  }

  return (
    <div className="h-screen flex overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Desktop Sidebar */}
      <div className={`hidden md:block shrink-0 transition-all duration-200 ${desktopSidebarOpen ? 'w-[264px]' : 'w-0 overflow-hidden'}`}>
        <Sidebar
          appTitle={appTitle}
          sessions={sessions}
          workspaces={workspaces}
          assignments={assignments}
          selectedWorkspaceId={selectedWorkspaceId}
          activeId={activeId}
          isNewChat={isNewChat}
          loading={sessionsLoading}
          wsConnected={wsConnected}
          darkMode={darkMode}
          authEnabled={auth.auth_enabled}
          onSelectWorkspace={handleSelectWorkspace}
          onCreateWorkspace={handleCreateWorkspace}
          onUpdateWorkspace={handleUpdateWorkspace}
          onDeleteWorkspace={handleDeleteWorkspace}
          onAssignWorkspace={handleAssignWorkspace}
          onSelectSession={handleSelectSession}
          onDeleteSession={handleDeleteSession}
          onNewChat={handleNewChat}
          onRefresh={() => void fetchSessions()}
          onOpenStatus={() => setStatusOpen(true)}
          onToggleTheme={() => setDarkMode((v) => !v)}
          onLogout={() => void handleLogout()}
          onCloseMobile={() => setMobileSidebarOpen(false)}
          onCollapseDesktop={() => setDesktopSidebarOpen(false)}
        />
      </div>

      {/* Mobile Sidebar Overlay */}
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-30 md:hidden flex bg-black/50 backdrop-blur-[1px]"
          onClick={() => setMobileSidebarOpen(false)}
        >
          <div className="h-full" onClick={(e) => e.stopPropagation()}>
            <Sidebar
              appTitle={appTitle}
              sessions={sessions}
              workspaces={workspaces}
              assignments={assignments}
              selectedWorkspaceId={selectedWorkspaceId}
              activeId={activeId}
              isNewChat={isNewChat}
              loading={sessionsLoading}
              wsConnected={wsConnected}
              darkMode={darkMode}
              authEnabled={auth.auth_enabled}
              onSelectWorkspace={handleSelectWorkspace}
              onCreateWorkspace={handleCreateWorkspace}
              onUpdateWorkspace={handleUpdateWorkspace}
              onDeleteWorkspace={handleDeleteWorkspace}
              onAssignWorkspace={handleAssignWorkspace}
              onSelectSession={handleSelectSession}
              onDeleteSession={handleDeleteSession}
              onNewChat={handleNewChat}
              onRefresh={() => void fetchSessions()}
              onOpenStatus={() => {
                setMobileSidebarOpen(false)
                setStatusOpen(true)
              }}
              onToggleTheme={() => setDarkMode((v) => !v)}
              onLogout={() => void handleLogout()}
              onCloseMobile={() => setMobileSidebarOpen(false)}
              onCollapseDesktop={() => setMobileSidebarOpen(false)}
            />
          </div>
        </div>
      )}

      {/* Main Chat Column (Right Side) */}
      <main className="flex-1 flex flex-col min-w-0 h-full">
        {/* Minimal Top Header */}
        <header className="h-12 shrink-0 flex items-center justify-between gap-3 px-3 sm:px-5 bg-[var(--bg-canvas)]">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              className="md:hidden p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]"
              title="Open sidebar"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>

            {!desktopSidebarOpen && (
              <button
                type="button"
                onClick={() => setDesktopSidebarOpen(true)}
                className="hidden md:inline-flex p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]"
                title="Open sidebar"
              >
                <PanelLeftOpen className="w-4 h-4" />
              </button>
            )}

            {!isNewChat && (
              <div className="flex items-center gap-2 min-w-0 group">
                <h1 className="text-sm font-medium truncate text-[var(--text-primary)]">
                  {activeSession?.title || (activeId ? activeId.slice(0, 8) : '')}
                </h1>
                {activeIsRunning && (
                  <span className="w-1.5 h-1.5 rounded-full bg-[#d97757] animate-pulse shrink-0" />
                )}
                {activeId && (
                  <button
                    type="button"
                    onClick={handleCopyConvId}
                    className="opacity-0 group-hover:opacity-100 p-1 rounded text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-opacity"
                    title={`Copy ID: ${activeId}`}
                  >
                    {copiedId ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                  </button>
                )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {/* Always-visible agy server status pill */}
            <button
              type="button"
              onClick={() => setStatusOpen(true)}
              title={
                agyServer.recovering
                  ? 'agy server is restarting...'
                  : agyServer.running
                    ? 'agy server: running (click for details)'
                    : `agy server offline: ${agyServer.reason || 'click to manage'}`
              }
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
                agyServer.recovering
                  ? 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400'
                  : agyServer.running
                    ? 'border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                    : 'border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-400'
              }`}
            >
              {agyServer.recovering ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : (
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    agyServer.running ? 'bg-emerald-500' : 'bg-red-500 animate-pulse'
                  }`}
                />
              )}
              <span>
                {agyServer.recovering
                  ? 'Restarting...'
                  : agyServer.running
                    ? 'agy server'
                    : 'agy offline'}
              </span>
            </button>

            {!isNewChat && (
              <button
                type="button"
                onClick={handleNewChat}
                title="New session"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
              >
                <Plus className="w-3.5 h-3.5 text-[#d97757]" />
                <span className="hidden sm:inline">New</span>
              </button>
            )}
            {!isNewChat && activeId && (
              <>
                {artifacts.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setArtifactsOpen(true)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
                  >
                    <FileCode2 className="w-3.5 h-3.5 text-[#d97757]" />
                    <span>{artifacts.length}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    void fetchMessages(activeId)
                    void fetchArtifacts(activeId)
                  }}
                  title="Refresh"
                  className="p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)] transition-colors"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${messagesLoading ? 'animate-spin' : ''}`} />
                </button>
              </>
            )}
          </div>
        </header>

        {/* Body: New Chat Centered Landing OR Active Chat Transcript */}
        {isNewChat ? (
          <div className="flex-1 flex flex-col items-center justify-center px-4 pb-20">
            <div className="w-full max-w-[720px] flex flex-col items-center">
              <div className="flex items-center gap-2.5 mb-7">
                <Sparkles className="w-6 h-6 text-[#d97757]" />
                <h2 className="font-serif text-2xl sm:text-3xl font-normal tracking-tight text-[var(--text-primary)]">
                  What can I help you with?
                </h2>
              </div>

              {turnError && (
                <div className="w-full mb-4 p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span className="whitespace-pre-wrap">{turnError}</span>
                </div>
              )}

              {submitting && (
                <div className="w-full mb-4 flex items-center justify-center gap-2 text-xs text-[var(--text-muted)]">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-[#d97757]" />
                  <span>Creating new session...</span>
                </div>
              )}

              <Composer
                value={draft}
                onChange={setDraft}
                onSend={() => void handleSend()}
                onStop={() => void handleStop()}
                isRunning={false}
                disabled={submitting}
                placeholder="How can I help you today?"
                showCwd
                cwd={newChatCwd}
                onCwdChange={setNewChatCwd}
                models={models}
                modelsLoading={modelsLoading}
                modelsError={modelsError}
                onRefreshModels={() => void fetchModels(true)}
                selectedModel={selectedModel}
                onSelectModel={setSelectedModel}
              />
            </div>
          </div>
        ) : (
          <>
            <div
              ref={chatScrollRef}
              onScroll={handleScroll}
              className="flex-1 overflow-y-auto px-4 sm:px-6 py-2"
            >
              <div className="max-w-[720px] mx-auto">
                {hasMore && (
                  <div className="flex justify-center pb-4">
                    <button
                      type="button"
                      onClick={() => void handleLoadOlder()}
                      disabled={loadingOlder}
                      className="px-3.5 py-1.5 rounded-full text-xs border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)] transition-colors"
                    >
                      {loadingOlder ? 'Loading...' : 'Load older messages'}
                    </button>
                  </div>
                )}

                {messagesLoading && messages.length === 0 ? (
                  <div className="py-16 flex items-center justify-center gap-2 text-sm text-[var(--text-muted)]">
                    <Loader2 className="w-4 h-4 animate-spin text-[#d97757]" />
                    <span>Loading conversation...</span>
                  </div>
                ) : messages.length === 0 && !activeIsRunning ? (
                  <div className="py-16 text-center text-sm text-[var(--text-muted)]">
                    No messages in this session yet. Send a message below to get started.
                  </div>
                ) : (
                  messages.map((msg) => (
                    <MessageBubble
                      key={msg.id}
                      message={msg}
                      onAnswerQuestion={handleAnswerQuestion}
                    />
                  ))
                )}

                {activeIsRunning && (
                  <LiveAssistantBubble
                    snapshot={activeSnapshot}
                    onAnswerQuestion={handleAnswerQuestion}
                    onSendConfirmation={handleSendConfirmation}
                  />
                )}

                {turnError && (
                  <div className="my-3 p-3.5 rounded-xl bg-red-500/10 border border-red-500/20 text-red-600 dark:text-red-400 text-xs space-y-2.5">
                    <div className="flex items-start gap-2">
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                      <span className="whitespace-pre-wrap">{turnError}</span>
                    </div>
                    {isServerError && (
                      <div className="pl-6">
                        <button
                          type="button"
                          disabled={restartingServer}
                          onClick={() => void handleForceRestartServer()}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#d97757] hover:bg-[#c76444] disabled:opacity-50 text-white text-xs font-medium transition-colors"
                        >
                          {restartingServer ? 'Restarting agy server...' : 'Force Restart agy server'}
                        </button>
                      </div>
                    )}
                  </div>
                )}

                <div ref={bottomRef} className="h-4" />
              </div>
            </div>

            <div className="shrink-0 px-4 sm:px-6 pb-4 pt-2 bg-gradient-to-t from-[var(--bg-canvas)] via-[var(--bg-canvas)] to-transparent">
              <Composer
                value={draft}
                onChange={setDraft}
                onSend={() => void handleSend()}
                onStop={() => void handleStop()}
                isRunning={activeIsRunning}
                disabled={submitting}
                models={models}
                modelsLoading={modelsLoading}
                modelsError={modelsError}
                onRefreshModels={() => void fetchModels(true)}
                selectedModel={selectedModel}
                onSelectModel={setSelectedModel}
              />
            </div>
          </>
        )}
      </main>

      <ArtifactsDrawer
        open={artifactsOpen}
        conversationId={activeId}
        artifacts={artifacts}
        onRefresh={() => activeId && void fetchArtifacts(activeId)}
        onClose={() => setArtifactsOpen(false)}
      />

      <StatusDrawer open={statusOpen} onClose={() => setStatusOpen(false)} />

      {/* Floating agy server Down / Waiting Restart Pop-up */}
      {agyServer.known && !agyServer.running && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 w-[380px] max-w-[calc(100vw-2rem)] rounded-2xl border border-amber-500/30 bg-[var(--bg-surface)] p-4 shadow-2xl">
          <div className="flex items-start gap-3">
            <div
              className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                agyServer.recovering
                  ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                  : 'bg-red-500/15 text-red-600 dark:text-red-400'
              }`}
            >
              {agyServer.recovering ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <AlertCircle className="w-4 h-4" />
              )}
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-[var(--text-primary)]">
                {agyServer.recovering
                  ? 'Waiting for agy server restart...'
                  : 'agy server is offline'}
              </div>
              <p className="mt-1 text-[11px] text-[var(--text-secondary)] break-words">
                {agyServer.recovering
                  ? 'Auto-recovery is restarting the shared agy server. Please wait a moment.'
                  : agyServer.reason || 'Shared agy server stopped or became unreachable.'}
              </p>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={restartingServer}
                  onClick={() => void handleServerControl('start')}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs border border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-surface-hover)] disabled:opacity-50 text-[var(--text-primary)] transition-colors"
                >
                  <RotateCw className={`w-3 h-3 ${restartingServer ? 'animate-spin' : ''}`} />
                  <span>Restart</span>
                </button>
                <button
                  type="button"
                  disabled={restartingServer}
                  onClick={() => void handleServerControl('force_restart')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#d97757] hover:bg-[#c76444] disabled:opacity-50 text-white transition-colors"
                >
                  <Zap className="w-3 h-3" />
                  <span>{restartingServer ? 'Restarting...' : 'Force Restart'}</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Floating Update Available Pop-up */}
      {updateInfo?.update_available &&
        updateInfo.latest_commit !== dismissedUpdateCommit && (
          <div className="fixed bottom-5 right-5 z-50 w-80 max-w-[calc(100vw-2.5rem)] rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-xl">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <div className="w-7 h-7 rounded-lg bg-[#d97757]/15 text-[#d97757] flex items-center justify-center shrink-0">
                  <Download className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-[var(--text-primary)]">
                    Update available
                  </div>
                  <div className="text-[11px] font-mono text-[var(--text-muted)] truncate">
                    {updateInfo.current_commit} → {updateInfo.latest_commit} ({updateInfo.behind} new)
                  </div>
                </div>
              </div>
              {!updatingFromPopup && (
                <button
                  type="button"
                  onClick={handleDismissUpdate}
                  title="Dismiss"
                  className="p-1 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {updateInfo.commits[0] && (
              <p className="mt-2.5 text-[11px] font-mono text-[var(--text-secondary)] truncate">
                {updateInfo.commits[0]}
              </p>
            )}

            {updateInfo.dirty && (
              <p className="mt-2 text-[11px] text-amber-600 dark:text-amber-400">
                Uncommitted local changes detected.
              </p>
            )}

            {updatePopupError && (
              <p className="mt-2 text-[11px] text-red-500 break-words">{updatePopupError}</p>
            )}

            <div className="mt-3 flex items-center justify-end gap-2">
              {!updatingFromPopup && (
                <button
                  type="button"
                  onClick={handleDismissUpdate}
                  className="px-2.5 py-1.5 rounded-lg text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)]"
                >
                  Later
                </button>
              )}
              <button
                type="button"
                disabled={updatingFromPopup || updateInfo.dirty}
                onClick={() => void handlePopupUpdate()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#d97757] hover:bg-[#c76444] disabled:opacity-50 text-white transition-colors"
              >
                {updatingFromPopup ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Updating...</span>
                  </>
                ) : (
                  <span>Update &amp; Restart</span>
                )}
              </button>
            </div>
          </div>
        )}
    </div>
  )
}
