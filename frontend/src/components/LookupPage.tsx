import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { getDebateStatus } from '../api';
import './LookupPage.css';

function LookupPage() {
  const navigate = useNavigate();

  const [debateId, setDebateId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    const id = debateId.trim();
    if (!id) {
      setError('Please enter a debate ID.');
      return;
    }

    setChecking(true);
    try {
      // Validate the ID exists before routing so the results page
      // doesn't sit retrying forever on an unknown debate.
      await getDebateStatus(id);
      navigate(`/debates/${id}`);
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 404) {
        setError('No debate found with that ID.');
      } else {
        setError('Could not look up that debate. Please try again.');
      }
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="lookup-page">
      <h2 className="lookup-title">View Past Results</h2>
      <p className="lookup-subtitle">
        Enter the debate ID you received when the debate was submitted to view its
        results.
      </p>

      <form className="lookup-form" onSubmit={handleSubmit}>
        <label htmlFor="debate-id" className="lookup-label">
          Debate ID
        </label>
        <div className="lookup-input-row">
          <input
            id="debate-id"
            type="text"
            className="lookup-input"
            placeholder="e.g. 3f9a1c72-8b4e-4d5a-9c21-0e7b2f6a1d34"
            value={debateId}
            onChange={(e) => setDebateId(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={error ? 'true' : undefined}
            aria-describedby={error ? 'lookup-error' : undefined}
          />
          <button type="submit" className="lookup-btn" disabled={checking}>
            {checking ? (
              <>
                <span className="lookup-spinner" aria-hidden="true" />
                Looking up…
              </>
            ) : (
              'View Results'
            )}
          </button>
        </div>

        {error && (
          <div id="lookup-error" className="lookup-error" role="alert">
            {error}
          </div>
        )}
      </form>
    </div>
  );
}

export default LookupPage;
