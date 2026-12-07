import { MemoryRouter } from 'react-router-dom'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ProjectsPage from './ProjectsPage'

const existingProject = {
  id: '11111111-1111-1111-1111-111111111111',
  project_code: 'hooshyar-existing',
  name: 'انفصال شایستگی مدیران حرفه‌ای در سازمان‌های دولتی ایران',
  description: 'پروژه پژوهشی موجود',
  status: 'active',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

describe('ProjectsPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loads and displays existing projects', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify([existingProject]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(
      <MemoryRouter>
        <ProjectsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(existingProject.name)).toBeInTheDocument()
  })

  it('creates a project through POST /projects', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ...existingProject,
            id: '22222222-2222-2222-2222-222222222222',
            project_code: 'generated-project',
            name: 'پروژه آزمایشی',
            description: 'توضیح آزمایش',
          }),
          {
            status: 201,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      )

    render(
      <MemoryRouter>
        <ProjectsPage />
      </MemoryRouter>,
    )

    await screen.findByText('هنوز پروژه‌ای ندارد')
    await userEvent.click(
      screen.getByRole('button', { name: 'افزودن پروژه جدید' }),
    )
    await userEvent.type(
      screen.getByLabelText(/نام پروژه/i),
      'پروژه آزمایشی',
    )
    await userEvent.type(
      screen.getByLabelText(/توضیح کوتاه/i),
      'توضیح آزمایش',
    )
    await userEvent.click(screen.getByRole('button', { name: 'ایجاد پروژه' }))

    expect(await screen.findByText('پروژه آزمایشی')).toBeInTheDocument()

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledTimes(2)
    })
    const postCall = vi.mocked(fetch).mock.calls[1]
    expect(postCall[0]).toBe('/api/projects')
    expect(postCall[1]?.method).toBe('POST')

    const payload = JSON.parse(String(postCall[1]?.body))
    expect(payload.name).toBe('پروژه آزمایشی')
    expect(payload.description).toBe('توضیح آزمایش')
    expect(payload.project_code).toBeTruthy()
  })
})
