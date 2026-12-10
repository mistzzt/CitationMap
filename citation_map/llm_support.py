# Copyright (c) 2024 Chen Liu
# All rights reserved.
"""Opt-in LLM rewriting of affiliation text into geocoder queries, enabled by OPENAI_API_KEY.
Coordinates always come from the geocoder. Optional: OPENAI_BASE_URL, OPENAI_MODEL, OPENAI_REASONING_EFFORT."""
import json
import os
from typing import Callable, Dict, List, Optional

DEFAULT_MODEL = 'gpt-4o-mini'
# Normalization is easy; reasoning models should not spend long thinking about it.
DEFAULT_REASONING_EFFORT = 'minimal'

# An affiliation maps to geocoder queries ordered specific to coarse, or None
# when the text names no real organization or place.
Normalization = Optional[List[str]]

_SYSTEM_PROMPT = (
    'You normalize messy academic affiliation strings from Google Scholar profiles '
    'into structured location information for geocoding. For each input string, '
    'extract the organization name, its city, and its country, using full canonical '
    'names, fixing typos, translating non-English names to English, and expanding '
    'acronyms (e.g. "MIT" -> "Massachusetts Institute of Technology", "UC Berkeley" -> '
    '"University of California, Berkeley"). Drop job titles, degrees, departments, '
    'and lab names that only qualify a larger organization.\n'
    'RULES:\n'
    '1. Only output a location when the string names a SPECIFIC, REAL organization, '
    'company, or place. You may infer the city and country of such a named entity '
    '(e.g. "Purdue University" -> West Lafayette, United States). For a company '
    'without a stated office, use its headquarters.\n'
    '2. If several organizations are listed, use the first current one (ignore '
    'entries marked as previous or as a past degree).\n'
    '3. If the string is a bare job title, role, degree, generic department, or '
    'field of study with NO named organization (e.g. "Researcher", "Assistant '
    'Professor", "Computer Science", "School of Computing", "Unknown affiliation"), '
    'set all fields to null. Returning null is correct and expected for such strings.\n'
    '4. Never invent a city or country that cannot be determined from a specifically '
    'named entity. When in doubt, return null.\n'
    'Respond with JSON only.'
)


def llm_enabled() -> bool:
    return bool(os.environ.get('OPENAI_API_KEY'))


def _candidate_queries(organization: Optional[str], city: Optional[str],
                       country: Optional[str]) -> Normalization:
    """Order queries from "Organization, City, Country" down to "Country"."""
    fields = [(value or '').strip() for value in (organization, city, country)]
    candidates = []
    for parts in (fields, fields[1:], fields[2:]):
        query = ', '.join(part for part in parts if part)
        if query and query not in candidates:
            candidates.append(query)
    return candidates or None


def normalize_affiliations(
    affiliation_names: List[str],
    on_batch: Callable[[Dict[str, Normalization]], None],
    batch_size: int = 25,
) -> None:
    """Normalize affiliations in batches, reporting each completed batch to on_batch.

    API errors propagate, so unfinished batches are retried on the next run.
    """
    try:
        import openai
    except ImportError as error:
        raise RuntimeError('OPENAI_API_KEY is set but the `openai` package is not installed. '
                           'Install it with: pip install "citation-map[llm]"') from error

    client = openai.OpenAI(base_url=os.environ.get('OPENAI_BASE_URL') or None)
    model = os.environ.get('OPENAI_MODEL') or DEFAULT_MODEL
    reasoning_effort = os.environ.get('OPENAI_REASONING_EFFORT', DEFAULT_REASONING_EFFORT) or None

    def complete(messages):
        nonlocal reasoning_effort
        options = dict(model=model, response_format={'type': 'json_object'}, messages=messages)
        if reasoning_effort is not None:
            try:
                return client.chat.completions.create(reasoning_effort=reasoning_effort, **options)
            except openai.BadRequestError:
                # Non-reasoning models reject this parameter; stop sending it.
                reasoning_effort = None
        return client.chat.completions.create(temperature=0, **options)

    for start in range(0, len(affiliation_names), batch_size):
        batch = affiliation_names[start:start + batch_size]
        request = {
            'instructions': (
                'Normalize each affiliation below. Return a JSON object of the form '
                '{"results": [{"id": <int>, "organization": <str|null>, '
                '"city": <str|null>, "country": <str|null>}, ...]} with exactly one '
                'entry per input id.'),
            'affiliations': [{'id': index, 'text': text} for index, text in enumerate(batch)],
        }
        response = complete([
            {'role': 'system', 'content': _SYSTEM_PROMPT},
            {'role': 'user', 'content': json.dumps(request, ensure_ascii=False)},
        ])
        results = {}
        for item in json.loads(response.choices[0].message.content).get('results', []):
            index = item.get('id')
            if isinstance(index, int) and 0 <= index < len(batch):
                results[batch[index]] = _candidate_queries(
                    item.get('organization'), item.get('city'), item.get('country'))
        # Affiliations missing from the response stay uncached and are retried later.
        on_batch(results)
