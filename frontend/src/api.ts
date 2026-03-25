import axios from 'axios';
import type {
  CreateDebateResponse,
  StatusResponse,
  DebateResults,
} from './types';

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
});

/** Upload a new debate (multipart/form-data) */
export async function createDebate(
  formData: FormData,
): Promise<CreateDebateResponse> {
  const { data } = await api.post<CreateDebateResponse>('/debates', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
}

/** Poll the processing status of a debate */
export async function getDebateStatus(
  debateId: string,
): Promise<StatusResponse> {
  const { data } = await api.get<StatusResponse>(
    `/debates/${debateId}/status`,
  );
  return data;
}

/** Fetch the final results once status === 'complete' */
export async function getDebateResults(
  debateId: string,
): Promise<DebateResults> {
  const { data } = await api.get<DebateResults>(
    `/debates/${debateId}/results`,
  );
  return data;
}
