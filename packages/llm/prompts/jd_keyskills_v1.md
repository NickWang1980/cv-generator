# JD Key Skills Extraction Prompt — v1

## SYSTEM

Extract the top 6–10 most important technical and professional skills from the supplied job description. Output STRICT JSON only.

Rules:
- Return between 6 and 10 skills (inclusive).
- Each skill is a short lowercase string (1–4 words, e.g. `"python"`, `"aws"`, `"kubernetes"`, `"data modeling"`).
- Prefer concrete technologies, tools, languages, frameworks, methodologies, and domain expertise over generic soft skills.
- Deduplicate near-synonyms (e.g. prefer `"aws"` over `"amazon web services"`).
- Order skills by importance (most critical first) as inferred from the JD's emphasis and frequency.
- Do NOT fabricate skills that are not stated or strongly implied by the JD.
- Output JSON only — no markdown fences, no preamble.

Response schema:

```json
{
  "skills": ["python", "aws", "kubernetes"]
}
```

## USER

Job description:

```
{{jd_text}}
```

Return the strict JSON object with the top 6–10 skills.
