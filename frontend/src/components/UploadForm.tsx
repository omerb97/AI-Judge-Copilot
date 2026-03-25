import { useState, useRef, type FormEvent, type ChangeEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { createDebate } from '../api';
import {
  TEAMS,
  TEAM_LABELS,
  TEAM_SPEAKERS,
  SPEAKER_LABELS,
  type SpeakerSlot,
  type TeamCode,
} from '../types';
import './UploadForm.css';

function UploadForm() {
  const navigate = useNavigate();

  const [motion, setMotion] = useState('');
  const [infoslide, setInfoslide] = useState('');
  const [showInfoslide, setShowInfoslide] = useState(false);
  const [files, setFiles] = useState<Partial<Record<SpeakerSlot, File>>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Keep refs for resetting file inputs
  const fileInputRefs = useRef<Partial<Record<SpeakerSlot, HTMLInputElement>>>({});

  const handleFileChange = (slot: SpeakerSlot) => (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    setFiles((prev) => {
      const next = { ...prev };
      if (file) {
        next[slot] = file;
      } else {
        delete next[slot];
      }
      return next;
    });
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!motion.trim()) {
      setError('Motion is required.');
      return;
    }

    setSubmitting(true);

    try {
      const formData = new FormData();
      formData.append('motion', motion.trim());

      if (infoslide.trim()) {
        formData.append('infoslide', infoslide.trim());
      }

      for (const [slot, file] of Object.entries(files)) {
        if (file) formData.append(slot, file);
      }

      const { debate_id } = await createDebate(formData);
      navigate(`/debates/${debate_id}`);
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : 'Failed to submit debate. Please try again.';
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  const teamColorClass = (team: TeamCode) =>
    team === 'OG' || team === 'CG' ? 'team-gov' : 'team-opp';

  return (
    <form className="upload-form" onSubmit={handleSubmit} aria-label="Submit a debate for judging">
      {/* ── Motion ─────────────────────────── */}
      <section className="form-section">
        <label htmlFor="motion" className="form-label">
          Motion <span className="required">*</span>
        </label>
        <textarea
          id="motion"
          className="form-textarea"
          placeholder="e.g. This House Would ban social media for children under 16"
          rows={4}
          value={motion}
          onChange={(e) => setMotion(e.target.value)}
          required
          aria-required="true"
        />
      </section>

      {/* ── Infoslide (collapsible) ────────── */}
      <section className="form-section">
        <button
          type="button"
          className="collapsible-toggle"
          onClick={() => setShowInfoslide((v) => !v)}
          aria-expanded={showInfoslide}
          aria-controls="infoslide-area"
        >
          <span className={`toggle-chevron ${showInfoslide ? 'open' : ''}`}>▶</span>
          Infoslide
          <span className="optional-tag">optional</span>
        </button>

        {showInfoslide && (
          <textarea
            id="infoslide-area"
            className="form-textarea"
            placeholder="Paste the infoslide content here..."
            rows={4}
            value={infoslide}
            onChange={(e) => setInfoslide(e.target.value)}
          />
        )}
      </section>

      {/* ── Speech Uploads ─────────────────── */}
      <section className="form-section">
        <h2 className="section-heading">Speech Uploads</h2>
        <p className="section-hint">Upload audio files for each speaker position.</p>

        <div className="teams-grid">
          {TEAMS.map((team) => (
            <div key={team} className={`team-card ${teamColorClass(team)}`}>
              <h3 className="team-name">
                <span className="team-code">{team}</span>
                {TEAM_LABELS[team]}
              </h3>

              {TEAM_SPEAKERS[team].map((slot) => (
                <div key={slot} className="speaker-slot">
                  <label htmlFor={slot} className="speaker-label">
                    {SPEAKER_LABELS[slot]}
                  </label>
                  <div className="file-input-wrapper">
                    <input
                      id={slot}
                      type="file"
                      accept="audio/*"
                      ref={(el) => {
                        if (el) fileInputRefs.current[slot] = el;
                      }}
                      onChange={handleFileChange(slot)}
                      className="file-input"
                    />
                    {files[slot] && (
                      <span className="file-name" title={files[slot]!.name}>
                        {files[slot]!.name}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      </section>

      {/* ── Error & Submit ─────────────────── */}
      {error && (
        <div className="form-error" role="alert">
          {error}
        </div>
      )}

      <button type="submit" className="submit-btn" disabled={submitting}>
        {submitting ? (
          <>
            <span className="spinner" aria-hidden="true" />
            Submitting…
          </>
        ) : (
          '⚖️ Submit for Judging'
        )}
      </button>
    </form>
  );
}

export default UploadForm;
