import { useEffect, useState, useCallback, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import { getDebateStatus, getDebateResults } from '../api';
import type {
  DebateStatus,
  DebateResults,
  TeamCode,
} from '../types';
import { TEAM_LABELS } from '../types';
import './ResultsPage.css';

const STATUS_MESSAGES: Record<DebateStatus, string> = {
  uploaded: 'Uploading…',
  transcribing: 'Transcribing speeches…',
  judging: 'Judges deliberating…',
  chair_deliberating: 'Chair deciding…',
  completed: 'Complete!',
  failed: 'An error occurred.',
};

const PROGRESS_STEPS: DebateStatus[] = [
  'uploaded',
  'transcribing',
  'judging',
  'chair_deliberating',
  'completed',
];

function rankBadge(rank: number) {
  const labels = ['🥇', '🥈', '🥉', '4th'];
  return labels[rank - 1] ?? `${rank}th`;
}

function teamColorClass(team: TeamCode) {
  return team === 'OG' || team === 'CG' ? 'result-gov' : 'result-opp';
}

function ResultsPage() {
  const { debateId } = useParams<{ debateId: string }>();

  const [status, setStatus] = useState<DebateStatus>('uploaded');
  const [results, setResults] = useState<DebateResults | null>(null);
  const [expandedJudges, setExpandedJudges] = useState<Set<string>>(new Set());
  const [pollError, setPollError] = useState<string | null>(null);

  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPolling = useCallback(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  }, []);

  // Poll status
  useEffect(() => {
    if (!debateId) return;

    let cancelled = false;

    const poll = async () => {
      try {
        const res = await getDebateStatus(debateId);
        if (cancelled) return;

        setStatus(res.status);
        setPollError(null);

        if (res.status === 'completed') {
          stopPolling();
          const data = await getDebateResults(debateId);
          if (!cancelled) setResults(data);
        } else if (res.status === 'failed') {
          stopPolling();
        }
      } catch {
        if (!cancelled) setPollError('Failed to fetch status. Retrying…');
      }
    };

    // Initial poll
    poll();

    // Interval poll every 5 s
    intervalRef.current = setInterval(poll, 5000);

    return () => {
      cancelled = true;
      stopPolling();
    };
  }, [debateId, stopPolling]);

  const toggleJudge = (judgeId: string) => {
    setExpandedJudges((prev) => {
      const next = new Set(prev);
      if (next.has(judgeId)) next.delete(judgeId);
      else next.add(judgeId);
      return next;
    });
  };

  // ─── Progress bar ────────────────────────
  const currentStepIdx = PROGRESS_STEPS.indexOf(status);

  return (
    <div className="results-page">
      <Link to="/" className="back-link">← Submit another debate</Link>

      <h2 className="results-title">Debate Results</h2>
      <p className="debate-id">ID: <code>{debateId}</code></p>

      {/* ── Progress tracker ── */}
      <div className="progress-tracker" role="progressbar" aria-valuenow={currentStepIdx + 1} aria-valuemin={1} aria-valuemax={PROGRESS_STEPS.length}>
        {PROGRESS_STEPS.map((step, i) => {
          let state: 'done' | 'active' | 'pending' = 'pending';
          if (i < currentStepIdx) state = 'done';
          else if (i === currentStepIdx) state = 'active';

          return (
            <div key={step} className={`progress-step ${state}`}>
              <div className="step-dot">
                {state === 'done' ? '✓' : state === 'active' ? (
                  <span className="pulse-dot" />
                ) : ''}
              </div>
              <span className="step-label">{STATUS_MESSAGES[step]}</span>
            </div>
          );
        })}
      </div>

      {pollError && (
        <div className="poll-error" role="alert">{pollError}</div>
      )}

      {status === 'failed' && (
        <div className="error-card" role="alert">
          <p>Something went wrong while processing this debate.</p>
          <Link to="/" className="retry-link">← Try again</Link>
        </div>
      )}

      {/* ── Results (visible once complete) ── */}
      {results && (
        <div className="results-content">
          {/* Final Ranking */}
          <section className="ranking-section">
            <h3 className="section-title">Final Ranking</h3>
            <div className="ranking-list">
              {results.final_ranking.map((entry) => (
                <div
                  key={entry.team}
                  className={`ranking-card ${teamColorClass(entry.team as TeamCode)}`}
                >
                  <span className="rank-badge">{rankBadge(entry.rank)}</span>
                  <div className="rank-info">
                    <span className="rank-team-code">{entry.team}</span>
                    <span className="rank-team-name">
                      {entry.team_name || TEAM_LABELS[entry.team as TeamCode] || entry.team}
                    </span>
                  </div>
                  {entry.total_score != null && (
                    <span className="rank-score">{entry.total_score} pts</span>
                  )}
                </div>
              ))}
            </div>
          </section>

          {/* Chair's Rationale */}
          <section className="rationale-section">
            <h3 className="section-title">Chair&apos;s Rationale</h3>
            <div className="rationale-card">
              <p>{results.chair_rationale}</p>
            </div>
          </section>

          {/* Individual Judges */}
          <section className="judges-section">
            <h3 className="section-title">Individual Judge Results</h3>

            {results.judge_results.map((judge) => {
              const isOpen = expandedJudges.has(judge.judge_id);
              return (
                <div key={judge.judge_id} className="judge-card">
                  <button
                    type="button"
                    className="judge-toggle"
                    onClick={() => toggleJudge(judge.judge_id)}
                    aria-expanded={isOpen}
                  >
                    <span className={`judge-chevron ${isOpen ? 'open' : ''}`}>▶</span>
                    <span className="judge-name">{judge.judge_name}</span>
                  </button>

                  {isOpen && (
                    <div className="judge-details">
                      <div className="judge-ranking">
                        {judge.ranking.map((entry) => (
                          <div
                            key={entry.team}
                            className={`mini-rank ${teamColorClass(entry.team as TeamCode)}`}
                          >
                            <span className="mini-rank-pos">{rankBadge(entry.rank)}</span>
                            <span className="mini-rank-team">
                              {entry.team_name || TEAM_LABELS[entry.team as TeamCode] || entry.team}
                            </span>
                          </div>
                        ))}
                      </div>
                      <div className="judge-rationale">
                        <h4>Rationale</h4>
                        <p>{judge.rationale}</p>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </section>
        </div>
      )}
    </div>
  );
}

export default ResultsPage;
