"""Shared data models used across all services."""

from enum import Enum
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional


class Speaker(str, Enum):
    OG_PM = "og_pm"      # Opening Govt - Prime Minister
    OG_DPM = "og_dpm"    # Opening Govt - Deputy Prime Minister
    OO_LO = "oo_lo"      # Opening Opp - Leader of Opposition
    OO_DLO = "oo_dlo"    # Opening Opp - Deputy Leader of Opposition
    CG_MG = "cg_mg"      # Closing Govt - Member of Government
    CG_GW = "cg_gw"      # Closing Govt - Government Whip
    CO_MO = "co_mo"      # Closing Opp - Member of Opposition
    CO_OW = "co_ow"      # Closing Opp - Opposition Whip


class Team(str, Enum):
    OG = "OG"  # Opening Government
    OO = "OO"  # Opening Opposition
    CG = "CG"  # Closing Government
    CO = "CO"  # Closing Opposition


SPEAKER_TO_TEAM = {
    Speaker.OG_PM: Team.OG,
    Speaker.OG_DPM: Team.OG,
    Speaker.OO_LO: Team.OO,
    Speaker.OO_DLO: Team.OO,
    Speaker.CG_MG: Team.CG,
    Speaker.CG_GW: Team.CG,
    Speaker.CO_MO: Team.CO,
    Speaker.CO_OW: Team.CO,
}

SPEAKER_DISPLAY_NAMES = {
    Speaker.OG_PM: "Prime Minister",
    Speaker.OG_DPM: "Deputy Prime Minister",
    Speaker.OO_LO: "Leader of Opposition",
    Speaker.OO_DLO: "Deputy Leader of Opposition",
    Speaker.CG_MG: "Member of Government",
    Speaker.CG_GW: "Government Whip",
    Speaker.CO_MO: "Member of Opposition",
    Speaker.CO_OW: "Opposition Whip",
}

TEAM_DISPLAY_NAMES = {
    Team.OG: "Opening Government",
    Team.OO: "Opening Opposition",
    Team.CG: "Closing Government",
    Team.CO: "Closing Opposition",
}


class DebateStatus(str, Enum):
    UPLOADED = "uploaded"
    TRANSCRIBING = "transcribing"
    JUDGING = "judging"
    CHAIR_DELIBERATING = "chair_deliberating"
    COMPLETED = "completed"
    FAILED = "failed"


class DebateMetadata(BaseModel):
    debate_id: str
    motion: str
    infoslide: Optional[str] = None
    status: DebateStatus = DebateStatus.UPLOADED
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    transcripts_completed: int = 0
    transcripts_total: int = 8
    judges_completed: int = 0
    judges_total: int = 5
    error_message: Optional[str] = None


class TranscriptionQueueMessage(BaseModel):
    debate_id: str
    speaker: Speaker
    audio_blob_path: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class JudgingQueueMessage(BaseModel):
    debate_id: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ChairQueueMessage(BaseModel):
    debate_id: str
    judge_count: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class TeamRanking(BaseModel):
    rank: int  # 1-4
    team: Team
    speaker_scores: Optional[dict] = None


class JudgeResult(BaseModel):
    judge_id: str
    judge_persona: str
    ranking: list[TeamRanking]
    rationale: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ChairResult(BaseModel):
    final_ranking: list[TeamRanking]
    rationale: str
    individual_judge_results: list[JudgeResult]
    timestamp: datetime = Field(default_factory=datetime.utcnow)
