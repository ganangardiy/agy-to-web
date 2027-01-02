import type {
  ArtifactItem,
  AuthState,
  MessagesResponse,
  ModelInfo,
  SessionInfo,
  SetupStatus,
  StatusResponse,
  UpdateStatus,
  UsageResponse,
  Workspace,
  WorkspacesResponse,
} from '../types'

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const data = await res.json()
      if (data?.detail) detail = String(data.detail)
    } catch {
      // ignore non-JSON error
    }
    const err = new Error(detail) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return res.json() as Promise<T>
}

export const api = {
  authMe: () => apiFetch<AuthState>('/api/auth/me'),
  setupStatus: () => apiFetch<SetupStatus>('/api/setup/status'),
  setupInstallAgy: () =>
    apiFetch<{ ok: boolean; exit_code: number; agy_bin: string; agy_found: boolean; output: string }>(
      '/api/setup/install-agy',
      { method: 'POST' },
    ),
  setupStartServer: () =>
    apiFetch<{ ok: boolean; output: string }>('/api/setup/start-server', {
      method: 'POST',
    }),
  setupComplete: (payload: {
    host: string
    port: number
    passcode: string
    cwd: string
    extra_args?: string
  }) =>
    apiFetch<{ ok: boolean; restart_required: boolean; host: string; port: number }>(
      '/api/setup/complete',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),
  login: (passcode: string) =>
    apiFetch<{ ok: boolean; authenticated: boolean }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ passcode }),
    }),
  logout: () =>
    apiFetch<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),

  listSessions: () =>
    apiFetch<{ sessions: SessionInfo[]; running_ids: string[] }>('/api/sessions'),

  createSession: (prompt: string, cwd?: string, model?: string, workspaceId?: string) =>
    apiFetch<{ conversation_id: string; status: string }>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify({
        prompt,
        cwd: cwd?.trim() || undefined,
        model: model?.trim() || undefined,
        workspace_id: workspaceId || undefined,
      }),
    }),

  getMessages: (conversationId: string, opts?: { limit?: number; beforeStep?: number }) => {
    const params = new URLSearchParams()
    if (opts?.limit) params.set('limit', String(opts.limit))
    if (opts?.beforeStep !== undefined) params.set('before_step', String(opts.beforeStep))
    const qs = params.toString()
    return apiFetch<MessagesResponse>(
      `/api/sessions/${encodeURIComponent(conversationId)}/messages${qs ? `?${qs}` : ''}`,
    )
  },

  sendMessage: (conversationId: string, prompt: string, cwd?: string, model?: string) =>
    apiFetch<{ ok: boolean; conversation_id: string }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/messages`,
      {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          cwd: cwd?.trim() || undefined,
          model: model?.trim() || undefined,
        }),
      },
    ),

  stopSession: (conversationId: string) =>
    apiFetch<{ ok: boolean; stopped: boolean }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/stop`,
      { method: 'POST' },
    ),

  answerQuestion: (conversationId: string, prompt: string, optionIndices?: number[]) =>
    apiFetch<{ ok: boolean; mode: string }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/answer`,
      {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          option_indices: optionIndices,
        }),
      },
    ),

  sendPtyInput: (conversationId: string, text: string) =>
    apiFetch<{ ok: boolean }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/input`,
      {
        method: 'POST',
        body: JSON.stringify({ text }),
      },
    ),

  deleteSession: (conversationId: string) =>
    apiFetch<{ ok: boolean; conversation_id: string }>(
      `/api/sessions/${encodeURIComponent(conversationId)}`,
      { method: 'DELETE' },
    ),

  listWorkspaces: () => apiFetch<WorkspacesResponse>('/api/workspaces'),
  createWorkspace: (name: string, cwd = '') =>
    apiFetch<{ workspace: Workspace }>('/api/workspaces', {
      method: 'POST',
      body: JSON.stringify({ name, cwd }),
    }),
  updateWorkspace: (workspaceId: string, payload: { name?: string; cwd?: string }) =>
    apiFetch<{ workspace: Workspace }>(`/api/workspaces/${encodeURIComponent(workspaceId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteWorkspace: (workspaceId: string) =>
    apiFetch<{ ok: boolean }>(`/api/workspaces/${encodeURIComponent(workspaceId)}`, {
      method: 'DELETE',
    }),
  assignSessionWorkspace: (conversationId: string, workspaceId: string | null) =>
    apiFetch<{ conversation_id: string; workspace_id: string | null }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/workspace`,
      {
        method: 'PUT',
        body: JSON.stringify({ workspace_id: workspaceId }),
      },
    ),

  listArtifacts: (conversationId: string) =>
    apiFetch<{ conversation_id: string; artifacts: ArtifactItem[] }>(
      `/api/sessions/${encodeURIComponent(conversationId)}/artifacts`,
    ),

  getArtifactText: async (conversationId: string, path: string): Promise<string> => {
    const url = `/api/sessions/${encodeURIComponent(conversationId)}/artifacts/file?path=${encodeURIComponent(path)}`
    const res = await fetch(url, { credentials: 'include' })
    if (!res.ok) throw new Error(`Failed to load artifact (${res.status})`)
    return res.text()
  },

  artifactFileUrl: (conversationId: string, path: string) =>
    `/api/sessions/${encodeURIComponent(conversationId)}/artifacts/file?path=${encodeURIComponent(path)}`,

  getStatus: (refresh = false) =>
    apiFetch<StatusResponse>(`/api/status${refresh ? '?refresh=true' : ''}`),
  getUsage: (refresh = false) =>
    apiFetch<UsageResponse>(`/api/usage${refresh ? '?refresh=true' : ''}`),
  controlServer: (action: 'start' | 'restart' | 'force_restart') =>
    apiFetch<{
      ok: boolean
      exit_code: number
      action: string
      output: string
      agy_server: { running: boolean; exit_code: number; output: string }
    }>(`/api/server/${action}`, { method: 'POST' }),
  listModels: (refresh = false) =>
    apiFetch<{ models: ModelInfo[] }>(`/api/models${refresh ? '?refresh=true' : ''}`),
  getUpdateStatus: (check = false) =>
    apiFetch<UpdateStatus>(`/api/update${check ? '?check=true' : ''}`),
  applyUpdate: () =>
    apiFetch<{
      ok: boolean
      updated: boolean
      restarting?: boolean
      current_commit?: string
      message: string
    }>('/api/update', { method: 'POST' }),
}

export function buildWsUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/ws`
}
