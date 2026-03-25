/* ──────────────────────────────────────────────
   Shared TypeScript types for the AI Judge Copilot frontend
   ────────────────────────────────────────────── */

/** Canonical team codes used throughout the API */
export type TeamCode = 'OG' | 'OO' | 'CG' | 'CO';

/** Canonical speaker slot keys (used as form-data field names) */
export type SpeakerSlot =
  | 'og_pm'
  | 'og_dpm'
  | 'oo_lo'
  | 'oo_dlo'
  | 'cg_mg'
  | 'cg_gw'
  | 'co_mo'
  | 'co_ow';

/** Human-readable labels */
export const TEAM_LABELS: Record<TeamCode, string> = {
  OG: 'Opening Government',
  OO: 'Opening Opposition',
  CG: 'Closing Government',
  CO: 'Closing Opposition',
};

export const SPEAKER_LABELS: Record<SpeakerSlot, string> = {
  og_pm: 'Prime Minister',
  og_dpm: 'Deputy Prime Minister',
  oo_lo: 'Leader of Opposition',
  oo_dlo: 'Deputy Leader of Opposition',
  cg_mg: 'Member of Government',
  cg_gw: 'Government Whip',
  co_mo: 'Member of Opposition',
  co_ow: 'Opposition Whip',
};

/** Map each team to its two speaker slots */
export const TEAM_SPEAKERS: Record<TeamCode, [SpeakerSlot, SpeakerSlot]> = {
  OG: ['og_pm', 'og_dpm'],
  OO: ['oo_lo', 'oo_dlo'],
  CG: ['cg_mg', 'cg_gw'],
  CO: ['co_mo', 'co_ow'],
};

/** Ordered list of all teams for rendering */
export const TEAMS: TeamCode[] = ['OG', 'OO', 'CG', 'CO'];

/* ── API response shapes ── */

export type DebateStatus =
  | 'uploading'
  | 'transcribing'
  | 'judging'
  | 'chair_deciding'
  | 'complete'
  | 'error';

export interface StatusResponse {
  debate_id: string;
  status: DebateStatus;
  message?: string;
}

export interface TeamRanking {
  rank: number;
  team: TeamCode;
  team_name: string;
  total_score?: number;
}

export interface JudgeResult {
  judge_id: string;
  judge_name: string;
  ranking: TeamRanking[];
  rationale: string;
}

export interface DebateResults {
  debate_id: string;
  final_ranking: TeamRanking[];
  chair_rationale: string;
  judge_results: JudgeResult[];
}

export interface CreateDebateResponse {
  debate_id: string;
}
