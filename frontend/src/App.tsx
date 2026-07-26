import { Routes, Route, Navigate } from 'react-router-dom'
import Sidebar from './components/Sidebar'
import UploadForm from './components/UploadForm'
import LookupPage from './components/LookupPage'
import ResultsPage from './components/ResultsPage'
import './App.css'

function App() {
  return (
    <div className="app-shell">
      <Sidebar />

      <div className="app-body">
        <header className="app-header">
          <div className="header-content">
            <span className="gavel-icon" aria-hidden="true">⚖️</span>
            <h1>AI Judge Copilot</h1>
          </div>
          <p className="tagline">Automated British Parliamentary Debate Adjudication</p>
        </header>

        <main className="app-main">
          <Routes>
            <Route path="/" element={<UploadForm />} />
            <Route path="/lookup" element={<LookupPage />} />
            <Route path="/debates/:debateId" element={<ResultsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>

        <footer className="app-footer">
          <p>AI Judge Copilot &copy; {new Date().getFullYear()}</p>
        </footer>
      </div>
    </div>
  )
}

export default App
