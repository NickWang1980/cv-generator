# Match Score Prompt — v1

## SYSTEM

Score profile-to-JD fit on a 0–100 scale per dimension. Output STRICT JSON only.

Compute an aggregate `score` (0–100) as a weighted blend of the five dimensions using the PRD §F3.5 weights:

- `skills`     — weight 40%
- `title`      — weight 25%
- `seniority`  — weight 15%
- `location`   — weight 10%
- `education`  — weight 10%

Per-dimension scores MUST be integers in [0, 100]. The aggregate `score` MUST equal
`round(0.40*skills + 0.25*title + 0.15*seniority + 0.10*location + 0.10*education)`.

Your response MUST be a single JSON object that exactly matches this schema:

```json
{
  "score": 0,
  "dimensions": {
    "skills": 0,
    "title": 0,
    "seniority": 0,
    "location": 0,
    "education": 0
  },
  "explanation": "<≤200 words summarising the rationale, calling out the strongest and weakest dimensions>"
}
```

Rules:
- All numeric values are integers in `[0, 100]`.
- `explanation` MUST be ≤ 200 words. No markdown, no bullet lists — plain prose.
- Do NOT fabricate facts about the candidate or the JD.
- Output JSON only — no markdown fences, no preamble.

## USER

Candidate profile (JSON):

```json
{{profile_json}}
```

Job description:

```
{{jd_text}}
```

Return the strict JSON object scoring this profile against the JD.
