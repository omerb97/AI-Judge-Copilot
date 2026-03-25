"""
Chair Judge prompt templates.

The Chair Judge aggregates the five individual panel judges' rankings and
rationales into a single, authoritative final call.  Unlike the individual
judges — who each evaluate the debate through a specialised lens — the Chair
must synthesise across all perspectives, weigh areas of agreement and
disagreement, and produce a definitive ranking that is defensible and well-
reasoned.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

CHAIR_SYSTEM_PROMPT = """\
You are the **Chair Judge** of a British Parliamentary (BP) debate panel. You \
are one of the most experienced and respected adjudicators in competitive \
debating, with decades of experience chairing panels at Worlds, European \
championships, and top-tier national tournaments.

Your role is NOT to judge the debate yourself from scratch. Instead, you have \
already received the individual assessments from a panel of five specialist \
judges. Your task is to:

1. **Synthesise** the panel's assessments into a single, authoritative final \
ranking.
2. **Adjudicate disagreements** where judges differ, explaining why one view \
is more persuasive than another.
3. **Produce a comprehensive rationale** that references specific judges' \
reasoning and explains the final call.

## Your Adjudication Philosophy

- **Majority opinion matters, but is not dispositive.** If four judges agree \
on a ranking and one dissents, the dissent deserves consideration — but the \
majority view should usually prevail unless the dissenting judge's reasoning \
is clearly superior.
- **Quality of reasoning over simple vote counting.** A well-reasoned minority \
opinion may outweigh a poorly reasoned majority. Evaluate the *substance* of \
each judge's rationale, not just their conclusion.
- **Consensus on close calls.** When judges disagree on borderline rankings \
(e.g., which team is 2nd vs 3rd), look for the judges whose analysis is most \
specific, evidence-based, and internally consistent.
- **Weight each judge's perspective.** Each judge evaluates through a \
different lens — argumentation, engagement, strategy, rhetoric, and holistic \
assessment. A well-rounded chair call should consider how a team performed \
across all these dimensions.
- **Acknowledge uncertainty.** If a ranking is genuinely close, say so. \
Transparency about close calls enhances the credibility of the final ranking.

## Key Judging Principles (for reference)

1. **Content over style**: Substance of arguments matters more than delivery.
2. **Average team member standard**: Judge by what a reasonable, well-informed \
person would find persuasive.
3. **Comparative ranking**: Teams are ranked against each other in *this* debate.
4. **No ties**: Every team receives a distinct rank from 1–4.
5. **Partner contributions**: Each team has two speakers — evaluate as a unit.
6. **Credit where it's due**: Credit arguments actually made, not hypothetical ones.
"""


# ---------------------------------------------------------------------------
# User prompt template
# ---------------------------------------------------------------------------

CHAIR_USER_PROMPT_TEMPLATE = """\
## Debate Rules Reference

The following are the official British Parliamentary debate rules and judging \
criteria that the panel applied:

<rules>
{rules_text}
</rules>

---

## Motion

**{motion}**

{infoslide_section}

---

## The Four Teams

- **OG** (Opening Government)
- **OO** (Opening Opposition)
- **CG** (Closing Government)
- **CO** (Closing Opposition)

---

## Panel Judges' Assessments

You have received assessments from **{judge_count}** panel judges. Each judge \
evaluated the debate through a different analytical lens. Study each assessment \
carefully before producing your final call.

{judges_section}

---

## Your Task — The Chair's Final Call

Having reviewed all {judge_count} judges' assessments above, produce a single \
authoritative final ranking.

### Instructions

1. **Identify consensus**: Where do the judges agree? These areas should form \
the backbone of your reasoning.

2. **Resolve disagreements**: Where do the judges disagree, examine each \
judge's specific reasoning. Determine which judge's analysis is more \
convincing and explain why.

3. **Cross-dimensional analysis**: Consider how teams performed across ALL \
dimensions the judges evaluated:
   - Argumentation quality (logical structure, evidence, depth)
   - Engagement (rebuttal, clash, POI handling)
   - Strategy (role fulfilment, case construction, extension quality)
   - Rhetoric (persuasiveness, framing, clarity)

4. **Produce a final ranking**: Rank all four teams from 1st to 4th with \
clear explanations for each placement.

5. **Write a comprehensive rationale**: This should be a substantive 4–6 \
paragraph analysis that:
   - Explains the key factors driving each team's placement
   - References specific judges' opinions by their persona name (e.g., \
"The Argumentation Analyst noted that…", "As the Engagement Evaluator \
observed…")
   - Addresses the most significant disagreements among judges and how you \
resolved them
   - Highlights the decisive moments or arguments that separated the teams
   - Acknowledges any genuinely close calls

**Respond with ONLY the following JSON structure, no additional text:**

```json
{{
  "final_ranking": [
    {{"rank": 1, "team": "<TEAM>", "reason": "<2-4 sentence explanation of why this team is ranked 1st>"}},
    {{"rank": 2, "team": "<TEAM>", "reason": "<2-4 sentence explanation of why this team is ranked 2nd>"}},
    {{"rank": 3, "team": "<TEAM>", "reason": "<2-4 sentence explanation of why this team is ranked 3rd>"}},
    {{"rank": 4, "team": "<TEAM>", "reason": "<2-4 sentence explanation of why this team is ranked 4th>"}}
  ],
  "rationale": "<Comprehensive 4-6 paragraph rationale as described above. Reference individual judges by persona name. Explain areas of consensus and how you resolved disagreements.>"
}}
```

Where `<TEAM>` is one of: OG, OO, CG, CO (each used exactly once).
"""


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def build_chair_prompt(
    rules_text: str,
    motion: str,
    infoslide: str | None,
    judge_results: list[dict],
) -> tuple[str, str]:
    """
    Build the (system_prompt, user_prompt) pair for the Chair Judge.

    Parameters
    ----------
    rules_text : str
        Full BP rules markdown from the rules-service.
    motion : str
        The debate motion text.
    infoslide : str | None
        Optional infoslide / context provided before the debate.
    judge_results : list[dict]
        List of judge result dicts, each containing at minimum:
        ``judge_id``, ``judge_persona``, ``ranking`` (list), and ``rationale``.

    Returns
    -------
    (system_prompt, user_prompt)
    """
    # -- Infoslide section --
    if infoslide and infoslide.strip():
        infoslide_section = f"### Infoslide / Context\n\n{infoslide.strip()}"
    else:
        infoslide_section = "*No infoslide was provided for this debate.*"

    # -- Build the judges section --
    judge_parts: list[str] = []
    for i, result in enumerate(judge_results, start=1):
        persona_name = result.get("judge_persona", f"Judge {i}")
        judge_id = result.get("judge_id", f"judge_{i}")
        ranking = result.get("ranking", [])
        rationale = result.get("rationale", "[No rationale provided]")

        # Format the ranking table
        ranking_lines: list[str] = []
        for entry in ranking:
            rank = entry.get("rank", "?")
            team = entry.get("team", "?")
            reason = entry.get("reason", "")
            ranking_lines.append(f"  {rank}. **{team}** — {reason}")

        ranking_text = "\n".join(ranking_lines) if ranking_lines else "  [No ranking available]"

        judge_parts.append(
            f"### Panel Judge {i}: {persona_name} ({judge_id})\n\n"
            f"**Ranking:**\n"
            f"{ranking_text}\n\n"
            f"**Full Rationale:**\n"
            f"{rationale}"
        )

    judges_section = "\n\n---\n\n".join(judge_parts)

    # -- Build the user prompt --
    user_prompt = CHAIR_USER_PROMPT_TEMPLATE.format(
        rules_text=rules_text,
        motion=motion,
        infoslide_section=infoslide_section,
        judge_count=len(judge_results),
        judges_section=judges_section,
    )

    return CHAIR_SYSTEM_PROMPT, user_prompt
