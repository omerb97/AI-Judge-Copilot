# AI Judge Copilot — BP Debate Judging Panel

An AI-powered judging panel for British Parliamentary (BP) debate. Four teams debate a motion, and a panel of AI judges independently scores them, producing rankings (1st–4th) with rationales.

## Architecture

```
React Web App → Azure Queue Storage → Speech-to-Text → AI Judges (5x) → Chair Judge → Results
                                            ↕                  ↕              ↕
                                      Azure Blob Storage (audio, transcripts, judgments)
```

## Services

| Service | Description | Port |
|---------|-------------|------|
| `rules-service` | Serves BP debate rules from pre-loaded documents | 8001 |
| `api-gateway` | Handles uploads, manages debate sessions | 8000 |
| `speech-to-text-service` | Transcribes audio via Azure Speech Service | 8002 |
| `judge-service` | AI judges that rank teams independently | 8003 |
| `chair-judge-service` | Aggregates judge results into final ranking | 8004 |
| `frontend` | React web app for upload and results display | 3000 |

## Tech Stack

- **Frontend**: React + TypeScript
- **Backend**: Python + FastAPI
- **AI**: Azure AI Foundry
- **Speech**: Azure Speech Service
- **Storage**: Azure Blob + Queue Storage
- **Hosting**: Azure App Service + Static Web Apps

## BP Debate Teams

| Position | Team | Speakers |
|----------|------|----------|
| Opening Government (OG) | 1st Proposition | Prime Minister, Deputy Prime Minister |
| Opening Opposition (OO) | 1st Opposition | Leader of Opposition, Deputy Leader of Opposition |
| Closing Government (CG) | 2nd Proposition | Member of Government, Government Whip |
| Closing Opposition (CO) | 2nd Opposition | Member of Opposition, Opposition Whip |

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- Azure subscription with:
  - Storage Account (Blob + Queue)
  - Azure Speech Service
  - Azure AI Foundry
  - Azure App Service plan

### Environment Variables

Each service requires a `.env` file. See individual service READMEs for details. Common variables:

```env
AZURE_STORAGE_CONNECTION_STRING=<your-connection-string>
AZURE_STORAGE_ACCOUNT_NAME=<your-storage-account>
```

### Running a Service Locally

```bash
cd <service-name>
pip install -r requirements.txt
uvicorn app.main:app --reload --port <port>
```

## Data Flow

1. User uploads motion (text) and 8 speeches (audio) via web app
2. API Gateway stores audio in Blob Storage, pushes messages to transcription queue
3. Speech-to-Text worker transcribes each audio file, stores transcripts in Blob
4. When all transcripts ready, judging queue is triggered
5. 5 AI judges independently analyze speeches against rules and produce rankings
6. Chair judge aggregates all judge results into final ranking + rationale
7. Frontend displays final results with individual judge breakdowns
