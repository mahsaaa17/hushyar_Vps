import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ProjectWorkspacePage from './ProjectWorkspacePage'

const project = {
  id: 'project-1',
  project_code: 'existing',
  name: 'پروژه آزمایشی',
  description: null,
  status: 'active' as const,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const interview = {
  id: 'interview-1',
  project_id: 'project-1',
  interview_code: 'I01',
  title: 'مصاحبه شماره یک',
  metadata: null,
  created_at: '2026-01-01T00:00:00Z',
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockWorkspace(interviews = [interview]) {
  vi.mocked(fetch)
    .mockResolvedValueOnce(jsonResponse(project))
    .mockResolvedValueOnce(jsonResponse(interviews))

  for (let stage = 1; stage <= 5; stage += 1) {
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse([]))
  }
}

describe('ProjectWorkspacePage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loads project-specific interviews and stage routes', async () => {
    mockWorkspace()

    render(
      <MemoryRouter initialEntries={['/projects/project-1']}>
        <Routes>
          <Route
            path="/projects/:projectId"
            element={<ProjectWorkspacePage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(
      await screen.findByRole('heading', { name: 'پروژه آزمایشی' }),
    ).toBeInTheDocument()

    const interviewToggle = screen.getByRole('button', { name: /مصاحبه‌ها/ })
    expect(interviewToggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('مصاحبه شماره یک')).not.toBeInTheDocument()
    await userEvent.setup().click(interviewToggle)
    expect(interviewToggle).toHaveAttribute('aria-expanded', 'true')
    expect(await screen.findByText('مصاحبه شماره یک')).toBeInTheDocument()
    await userEvent.setup().click(interviewToggle)
    expect(interviewToggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('مصاحبه شماره یک')).not.toBeInTheDocument()

    expect(fetch).toHaveBeenCalledWith(
      '/api/projects/project-1',
      expect.any(Object),
    )
    expect(fetch).toHaveBeenCalledWith(
      '/api/projects/project-1/interviews',
      expect.any(Object),
    )
  })

  it('shows a project-specific error state', async () => {
    vi.mocked(fetch).mockRejectedValueOnce(new Error('پروژه یافت نشد'))

    render(
      <MemoryRouter initialEntries={['/projects/missing']}>
        <Routes>
          <Route
            path="/projects/:projectId"
            element={<ProjectWorkspacePage />}
          />
        </Routes>
      </MemoryRouter>,
    )

    expect(
      await screen.findByText('اطلاعات پروژه بارگذاری نشد'),
    ).toBeInTheDocument()
    expect(screen.getByText('پروژه یافت نشد')).toBeInTheDocument()
  })

  it('fetches and displays the selected interview source passages', async () => {
    const user = userEvent.setup()
    mockWorkspace()
    vi.mocked(fetch).mockResolvedValueOnce(
      jsonResponse({
        project_id: 'project-1',
        interview: {
          ...interview,
          metadata: { filename: 'مصاحبه شماره یک.docx' },
        },
        summary: {
          passages_count: 1,
          concepts_count: 1,
          concepts_without_codes: 0,
          concepts_without_evidence: 0,
        },
        passages: [{
          id: 'passage-1',
          source_key: 'I01-P0001',
          passage_text: 'متن واقعی شاهد از API',
          sequence_no: 1,
        }],
        concepts: [],
        table_rows: [{
          word_row: 2,
          interview_text: 'متن واقعی شاهد از API',
          concept_text: 'مفهوم واقعی',
          codes: ['کد واقعی'],
          source_passage_id: 'passage-1',
          source_passage_key: 'I01-P0001',
        }],
      }),
    )

    render(
      <MemoryRouter initialEntries={['/projects/project-1']}>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectWorkspacePage />} />
        </Routes>
      </MemoryRouter>,
    )

    await user.click(await screen.findByRole('button', { name: /مصاحبه‌ها/ }))
    await user.click(screen.getByRole('button', { name: 'نمایش' }))

    expect(await screen.findByText('متن واقعی شاهد از API')).toBeInTheDocument()
    expect(screen.getByText('مفهوم واقعی')).toBeInTheDocument()
    expect(screen.getByText('کد واقعی')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'متن مصاحبه' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'مفاهیم معنادار' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'کد' })).toBeInTheDocument()
    expect(screen.getByText('I01')).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith(
      '/api/projects/project-1/interviews/interview-1/analysis-input',
      expect.any(Object),
    )

    await user.click(screen.getByRole('button', { name: /بازگشت به فهرست/ }))
    expect(await screen.findByText('مصاحبه شماره یک')).toBeInTheDocument()
  })

  it('uploads a DOCX file and refreshes the interview list', async () => {
    const user = userEvent.setup()
    mockWorkspace()
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse({ ...interview, id: 'interview-2', interview_code: 'I02' }, 201))
      .mockResolvedValueOnce(
        jsonResponse([
          interview,
          { ...interview, id: 'interview-2', interview_code: 'I02', title: 'مصاحبه شماره دو' },
        ]),
      )

    render(
      <MemoryRouter initialEntries={['/projects/project-1']}>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectWorkspacePage />} />
        </Routes>
      </MemoryRouter>,
    )

    const file = new File(['docx test data'], 'مصاحبه شماره ۲.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })
    await user.upload(await screen.findByLabelText('انتخاب فایل مصاحبه'), file)

    expect(await screen.findByText('مصاحبه شماره دو')).toBeInTheDocument()
    expect(screen.getByText('2', { selector: 'span' })).toBeInTheDocument()
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith(
        '/api/projects/project-1/interviews',
        expect.objectContaining({
          method: 'POST',
          body: expect.any(FormData),
        }),
      )
    })
  })
})
