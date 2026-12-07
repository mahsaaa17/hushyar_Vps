import { Navigate, Route, Routes } from 'react-router-dom'
import ProjectsPage from './pages/ProjectsPage'
import ProjectWorkspacePage from './pages/ProjectWorkspacePage'
import StageWorkspacePage from './pages/StageWorkspacePage'
import AiSettingsPage from './pages/AiSettingsPage'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/projects" replace />} />
      <Route path="/projects" element={<ProjectsPage />} />
      <Route
        path="/projects/:projectId"
        element={<ProjectWorkspacePage />}
      />
      <Route
        path="/projects/:projectId/stages/:stageNumber"
        element={<StageWorkspacePage />}
      />
      <Route path="/settings/ai" element={<AiSettingsPage />} />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  )
}
