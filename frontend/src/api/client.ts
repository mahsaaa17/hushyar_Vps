import type {
  CreateProjectPayload,
  Interview,
  Project,
  StageVersion,
  InterviewAnalysisInput,
  ConceptReview,
  AnalysisJobResponse,
  AxialProposal,
  Stage2InputPreview,
  ParadigmRepositoryItem,
  CategoryDevelopmentItem,
  MergeProposal,
  TheoreticalProposal,
  TheoreticalModel,
  Stage1ReviewBundles,
  Stage1ManualPreview,
  Stage1ManualResults,
} from '../types/project'

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL as
  | string
  | undefined

export const API_BASE_URL = (configuredBaseUrl || '/api').replace(/\/$/, '')

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers)
  if (
    !(typeof FormData !== 'undefined' && options.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  })

  if (!response.ok) {
    let message = 'خطا در ارتباط با سرور'
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') {
        message = body.detail
      }
    } catch {
      // Keep the default Persian error message.
    }
    throw new Error(message)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return response.json() as Promise<T>
}

export const projectsApi = {
  list: () => request<Project[]>('/projects'),
  get: (projectId: string) =>
    request<Project>(`/projects/${encodeURIComponent(projectId)}`),
  create: (payload: CreateProjectPayload) =>
    request<Project>('/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}

export const interviewsApi = {
  list: (projectId: string) =>
    request<Interview[]>(
      `/projects/${encodeURIComponent(projectId)}/interviews`,
    ),
  upload: (projectId: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<Interview>(
      `/projects/${encodeURIComponent(projectId)}/interviews`,
      { method: 'POST', body: formData },
    )
  },
}

export const stagesApi = {
  versions: (projectId: string, stageNumber: number, scopeKey?: string) => {
    const query = scopeKey ? `?scope_key=${encodeURIComponent(scopeKey)}` : ''
    return request<StageVersion[]>(
      `/projects/${encodeURIComponent(projectId)}/stages/${stageNumber}/versions${query}`,
    )
  },
  createVersion: (
    projectId: string,
    stageNumber: number,
    payload: Record<string, unknown>,
  ) =>
    request<StageVersion>(
      `/projects/${encodeURIComponent(projectId)}/stages/${stageNumber}/versions`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
}

export const stage1Api = {
  analysisInput: (projectId: string, interviewId: string) =>
    request<InterviewAnalysisInput>(
      `/projects/${encodeURIComponent(projectId)}/interviews/${encodeURIComponent(interviewId)}/analysis-input`,
    ),
  reviews: (projectId: string, versionId: string) =>
    request<ConceptReview[]>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/concept-reviews`,
    ),
  decideReview: (
    projectId: string,
    reviewId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/concept-reviews/${encodeURIComponent(reviewId)}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  approveVersion: (
    projectId: string,
    versionId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/approve`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  createReviewBundles: (projectId: string, versionId: string) =>
    request<Stage1ReviewBundles>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-review-bundles`,
      { method: 'POST' },
    ),
  saveManualPaste: (
    projectId: string,
    versionId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Stage1ManualPreview>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-pastes`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  confirmManualPaste: (
    projectId: string,
    versionId: string,
    pasteId: string,
    replacementConfirmed = false,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-pastes/${encodeURIComponent(pasteId)}/confirm`,
      { method: 'POST', body: JSON.stringify({
        replacement_confirmed: replacementConfirmed,
        actor: 'researcher',
      }) },
    ),
  manualResults: (projectId: string, versionId: string) =>
    request<Stage1ManualResults>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-review-results`,
    ),
  decideManualResult: (
    projectId: string,
    resultId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/stage1-review-results/${encodeURIComponent(resultId)}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  lockInterview: (projectId: string, versionId: string, researcher = 'researcher') =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-lock`,
      { method: 'POST', body: JSON.stringify({ researcher }) },
    ),
  unlockInterview: (
    projectId: string,
    versionId: string,
    reason: string,
    researcher = 'researcher',
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage1-unlock`,
      { method: 'POST', body: JSON.stringify({ reason, researcher }) },
    ),
}

export const jobsApi = {
  create: (projectId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  get: (projectId: string, jobId: string) =>
    request<AnalysisJobResponse>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs/${encodeURIComponent(jobId)}`,
    ),
  active: (projectId: string, versionId: string) =>
    request<AnalysisJobResponse | null>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/active-analysis-job`,
    ),
  run: (projectId: string, jobId: string) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs/${encodeURIComponent(jobId)}/run`,
      { method: 'POST' },
    ),
  resume: (projectId: string, jobId: string) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs/${encodeURIComponent(jobId)}/resume`,
      { method: 'POST' },
    ),
  cancel: (projectId: string, jobId: string) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' },
    ),
  pause: (projectId: string, jobId: string) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/analysis-jobs/${encodeURIComponent(jobId)}/pause`,
      { method: 'POST' },
    ),
}

export const stage2Api = {
  inputPreview: (
    projectId: string,
    versionId: string,
    interviewId: string,
  ) =>
    request<Stage2InputPreview>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/stage2-input?interview_id=${encodeURIComponent(interviewId)}`,
    ),
  get: (projectId: string, versionId: string) =>
    request<AxialProposal>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/axial-coding`,
    ),
  decideProposal: (projectId: string, proposalId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/axial-coding/${encodeURIComponent(proposalId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  decideCategory: (projectId: string, categoryId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/axial-coding/categories/${encodeURIComponent(categoryId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  decideClassification: (
    projectId: string,
    itemId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/axial-coding/items/${encodeURIComponent(itemId)}/classification`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  decideUnassigned: (
    projectId: string,
    unassignedId: string,
    payload: Record<string, unknown>,
  ) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/axial-coding/unassigned/${encodeURIComponent(unassignedId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
}

export const stage3Api = {
  repositories: (projectId: string, versionId?: string) => {
    const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''
    return request<{ repositories: Record<string, ParadigmRepositoryItem[]> }>(
      `/projects/${encodeURIComponent(projectId)}/paradigm-repositories${query}`,
    )
  },
  repository: (projectId: string, repositoryName: string, versionId?: string) => {
    const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''
    return request<{ items: ParadigmRepositoryItem[] }>(
      `/projects/${encodeURIComponent(projectId)}/paradigm-repositories/${repositoryName}${query}`,
    )
  },
}

export const stage4Api = {
  categories: (projectId: string, versionId: string) =>
    request<{ items: CategoryDevelopmentItem[] }>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/categories`,
    ),
  detail: (projectId: string, versionId: string, itemId: string) =>
    request<CategoryDevelopmentItem>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/categories/${encodeURIComponent(itemId)}`,
    ),
  decideCategory: (projectId: string, itemId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/categories/${encodeURIComponent(itemId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  merges: (projectId: string, versionId: string) =>
    request<{ items: MergeProposal[] }>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/merge-proposals`,
    ),
  mergeHistory: (projectId: string, versionId: string) =>
    request<{ items: Array<Record<string, unknown>> }>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/merge-history`,
    ),
  decideMerge: (projectId: string, proposalId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/merge-proposals/${encodeURIComponent(proposalId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
}

export const stage5Api = {
  proposals: (projectId: string, versionId: string) =>
    request<{ relationships: TheoreticalProposal[]; core_categories: TheoreticalProposal[] }>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/theoretical-proposals`,
    ),
  decideRelationship: (projectId: string, proposalId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-relationships/${encodeURIComponent(proposalId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  decideCore: (projectId: string, proposalId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-core-categories/${encodeURIComponent(proposalId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  createModel: (projectId: string, versionId: string, payload: Record<string, unknown>) =>
    request<TheoreticalModel>(
      `/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/theoretical-models`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  models: (projectId: string, versionId?: string) => {
    const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''
    return request<TheoreticalModel[]>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-models${query}`,
    )
  },
  model: (projectId: string, modelId: string) =>
    request<TheoreticalModel>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-models/${encodeURIComponent(modelId)}`,
    ),
  modelJson: (projectId: string, modelId: string) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-models/${encodeURIComponent(modelId)}/json`,
    ),
  mermaid: (projectId: string, modelId: string) =>
    request<{ mermaid: string }>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-models/${encodeURIComponent(modelId)}/mermaid`,
    ),
  decideModel: (projectId: string, modelId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-models/${encodeURIComponent(modelId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  decideCoherence: (projectId: string, findingId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/projects/${encodeURIComponent(projectId)}/theoretical-coherence-findings/${encodeURIComponent(findingId)}/decision`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
}

export const aiSettingsApi = {
  get: () =>
    request<{
      configured: boolean
      provider: string | null
      model: string | null
      has_api_key: boolean
      updated_at?: string
    }>('/settings/ai'),
  save: (payload: { provider: string; model: string; api_key?: string }) =>
    request<Record<string, unknown>>('/settings/ai', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  test: (payload: { provider: string; model: string; api_key?: string }) =>
    request<Record<string, unknown>>('/settings/ai/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  remove: () =>
    request<{ deleted: boolean; configured: boolean; has_api_key: boolean }>(
      '/settings/ai',
      { method: 'DELETE' },
    ),
}
