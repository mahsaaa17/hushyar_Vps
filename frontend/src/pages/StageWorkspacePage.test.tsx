import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import StageWorkspacePage from './StageWorkspacePage'
import AiSettingsPage from './AiSettingsPage'

const projectId = 'project-1'
const interviewId = 'interview-1'
const versionId = 'version-1'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderStageOne() {
  return render(
    <MemoryRouter initialEntries={[`/projects/${projectId}/stages/1`]}>
      <Routes>
        <Route
          path="/projects/:projectId/stages/:stageNumber"
          element={<StageWorkspacePage />}
        />
      </Routes>
    </MemoryRouter>,
  )
}

describe('Stage and AI placeholders', () => {
  it('renders the stage route using project and stage IDs', () => {
    render(
      <MemoryRouter initialEntries={['/projects/project-1/stages/3']}>
        <Routes>
          <Route
            path="/projects/:projectId/stages/:stageNumber"
            element={<StageWorkspacePage />}
          />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('مخازن پارادایمی')).toBeInTheDocument()
  })

  it('renders the global AI settings placeholder', () => {
    render(
      <MemoryRouter initialEntries={['/settings/ai']}>
        <Routes>
          <Route path="/settings/ai" element={<AiSettingsPage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(
      screen.getByRole('heading', { name: 'تنظیمات هوش مصنوعی' }),
    ).toBeInTheDocument()
  })
})

describe('Stage 1 analysis start', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('enables analysis for a selected interview and creates a scoped version and job', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'

      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([
          {
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: null,
            metadata: {},
            created_at: '',
          },
        ])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([])
      }
      if (url.endsWith(`/interviews/${interviewId}/analysis-input`)) {
        return jsonResponse({
          summary: {
            passages_count: 1,
            concepts_count: 1,
            concepts_without_evidence: 0,
          },
        })
      }
      if (url.endsWith('/settings/ai')) {
        return jsonResponse({
          configured: true,
          provider: 'groq',
          model: 'model-1',
          has_api_key: true,
        })
      }
      if (method === 'POST' && url.endsWith(`/stages/1/versions`)) {
        return jsonResponse({
          id: versionId,
          project_id: projectId,
          stage_number: 1,
          scope_key: `interview:${interviewId}`,
          version_number: 1,
          status: 'draft',
        }, 201)
      }
      if (url.endsWith(`/versions/${versionId}/concept-reviews`)) {
        return jsonResponse([])
      }
      if (method === 'POST' && url.endsWith('/analysis-jobs')) {
        return jsonResponse({ job_id: 'job-1', status: 'queued' }, 201)
      }
      if (method === 'POST' && url.endsWith('/analysis-jobs/job-1/run')) {
        return jsonResponse({ job_id: 'job-1', status: 'started' })
      }
      return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()

    const startButton = await screen.findByRole('button', { name: 'شروع تحلیل' })
    await waitFor(() => expect(startButton).toBeEnabled())
    fireEvent.click(startButton)

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/analysis-jobs'),
        expect.objectContaining({ method: 'POST' }),
      )
    })
    const createJobCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith('/analysis-jobs') && init?.method === 'POST',
    )
    expect(createJobCall).toBeDefined()
    const jobPayload = JSON.parse(String(createJobCall?.[1]?.body))
    expect(jobPayload).toMatchObject({
      stage_version_id: versionId,
      interview_id: interviewId,
    })
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/analysis-jobs/job-1/run') &&
          init?.method === 'POST',
      ),
    ).toBe(true)
    expect(
      fetchMock.mock.calls.some(([input]) =>
        String(input).includes(`scope_key=interview%3A${interviewId}`),
      ),
    ).toBe(true)
  })

  it('explains that concepts are missing and does not create an empty version', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([
          {
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: null,
            metadata: {},
            created_at: '',
          },
        ])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([])
      }
      if (url.endsWith(`/interviews/${interviewId}/analysis-input`)) {
        return jsonResponse({
          summary: {
            passages_count: 1,
            concepts_count: 0,
            concepts_without_evidence: 0,
          },
        })
      }
      if (url.endsWith('/settings/ai')) {
        return jsonResponse({
          configured: true,
          provider: 'groq',
          model: 'model-1',
          has_api_key: true,
        })
      }
      return jsonResponse({ detail: 'Unexpected request' }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()
    fireEvent.click(await screen.findByRole('button', { name: 'شروع تحلیل' }))

    expect(
      await screen.findByText('برای این مصاحبه هنوز مفهومی ثبت نشده است.'),
    ).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/stages/1/versions') &&
          init?.method === 'POST',
      ),
    ).toBe(false)
  })
})
