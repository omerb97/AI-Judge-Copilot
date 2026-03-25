import { Routes, Route, Navigate } from 'react-router-dom'
import UploadForm from './components/UploadForm'
import ResultsPage from './components/ResultsPage'
import './App.css'

function App() {
  return (
    <div className="app">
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
          <Route path="/debates/:debateId" element={<ResultsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>

      <footer className="app-footer">
        <p>AI Judge Copilot &copy; {new Date().getFullYear()}</p>
      </footer>
    </div>
  )
}

export default App
