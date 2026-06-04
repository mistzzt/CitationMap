# Copyright (c) 2024 Chen Liu
# All rights reserved.
'''
Opt-in LLM-assisted affiliation normalization.

Free-text affiliation strings scraped from Google Scholar are often too messy for
a plain OpenStreetMap (Nominatim) geocoder: acronyms (`MIT`), lab/department
prefixes, non-English names, or noisy blobs. This module asks an OpenAI-format
LLM to normalize such strings into a clean `Institution, City, Country` query that
Nominatim can actually resolve. The LLM never returns coordinates itself (to avoid
hallucinated lat/lon) -- it only cleans the text.

This feature is entirely opt-in: it is active only when `OPENAI_API_KEY` is set in
the environment (e.g. via `.envrc`). The `openai` package is an optional extra
(`pip install citation-map[llm]`) and is imported lazily so the default install is
unaffected.

Environment variables:
    OPENAI_API_KEY   Required to enable the feature. (read automatically by the SDK)
    OPENAI_BASE_URL  Optional; point at any OpenAI-compatible endpoint. (read by SDK)
    OPENAI_MODEL     Optional; model name. Defaults to 'gpt-4o-mini'.
'''
import json
import os
from typing import Dict, List, Optional

DEFAULT_MODEL = 'gpt-4o-mini'
# Reasoning models (gpt-5.x, o-series) can spend a long time "thinking" on what is a
# simple normalization task. Default to the lowest effort to keep latency/cost down.
# Override via OPENAI_REASONING_EFFORT (e.g. 'minimal', 'low', 'medium', 'high'); set
# it empty to omit the parameter entirely for endpoints that don't support it.
DEFAULT_REASONING_EFFORT = 'minimal'

_SYSTEM_PROMPT = (
    'You normalize messy academic affiliation strings into structured location '
    'information for geocoding. For each input string, extract the institution or '
    'organization name, its city, and its country, using full canonical names and '
    'expanding acronyms (e.g. "MIT" -> "Massachusetts Institute of Technology", '
    '"UC Berkeley" -> "University of California, Berkeley").\n'
    'CRITICAL RULES:\n'
    '1. Only output a location when the string names a SPECIFIC, REAL organization, '
    'company, or place. You may infer the city/country of such a named entity (e.g. '
    '"Purdue University" -> West Lafayette, United States).\n'
    '2. If the string is a bare job title, role, degree, generic department, or field '
    'of study with NO named institution (e.g. "Researcher", "Assistant Professor", '
    '"PhD Candidate", "Computer Science", "School of Computing", "Engineering", '
    '"Department of Physics"), set ALL fields (institution, city, country) to null. '
    'It is correct and expected to return null for such strings.\n'
    '3. NEVER guess or invent a city or country that is not determinable from a '
    'specifically named entity. When in doubt, return null rather than guessing.\n'
    'Respond with JSON only.'
)


def llm_enabled() -> bool:
    '''The LLM normalization path is active iff an API key is configured.'''
    return bool(os.environ.get('OPENAI_API_KEY'))


def _candidate_queries(institution: Optional[str], city: Optional[str], country: Optional[str]) -> Optional[List[str]]:
    '''
    Build ordered geocoder queries from the structured fields, most specific first:
        "Institution, City, Country" -> "City, Country" -> "Country".
    Nominatim often fails to match an institution-name-led string even with the right
    city/country, so the coarser fallbacks (city-level pin) recover those cases.
    Returns None if no usable field is present.
    '''
    institution = (institution or '').strip()
    city = (city or '').strip()
    country = (country or '').strip()

    candidates = []
    for parts in ((institution, city, country), (city, country), (country,)):
        query = ', '.join(p for p in parts if p)
        if query and query not in candidates:
            candidates.append(query)
    return candidates or None


def normalize_affiliations(affiliation_names: List[str], batch_size: int = 25) -> Dict[str, Optional[List[str]]]:
    '''
    Normalize a list of messy affiliation strings into clean geocoder queries.

    Returns a mapping {original_affiliation -> [ordered candidate queries] or None},
    where candidates run from most specific ("Institution, City, Country") to coarsest
    ("Country"); the caller tries them in order until one geocodes.
    Strings the LLM cannot resolve (or batches that error out) map to None.
    Processed in batches to minimize the number of API calls.

    Raises RuntimeError if the feature is enabled but the `openai` package is missing.
    '''
    result: Dict[str, Optional[List[str]]] = {name: None for name in affiliation_names}
    if not affiliation_names or not llm_enabled():
        return result

    try:
        from openai import OpenAI
    except ImportError as e:
        raise RuntimeError(
            'OPENAI_API_KEY is set but the `openai` package is not installed. '
            'Install the optional extra with: pip install "citation-map[llm]"'
        ) from e

    # OpenAI() reads OPENAI_API_KEY from the environment automatically. We pass
    # base_url explicitly so any OpenAI-compatible endpoint (Azure, vLLM, Together,
    # a local server, ...) can be targeted via OPENAI_BASE_URL.
    base_url = os.environ.get('OPENAI_BASE_URL') or None
    client = OpenAI(base_url=base_url)
    model = os.environ.get('OPENAI_MODEL') or DEFAULT_MODEL
    reasoning_effort = os.environ.get('OPENAI_REASONING_EFFORT', DEFAULT_REASONING_EFFORT) or None
    # Whether to send reasoning_effort; auto-disabled if the endpoint rejects it.
    send_reasoning = reasoning_effort is not None

    def _create(batch_messages, with_reasoning):
        kwargs = dict(
            model=model,
            temperature=0,
            response_format={'type': 'json_object'},
            messages=batch_messages,
        )
        if with_reasoning:
            kwargs['reasoning_effort'] = reasoning_effort
        return client.chat.completions.create(**kwargs)

    for start in range(0, len(affiliation_names), batch_size):
        batch = affiliation_names[start:start + batch_size]
        user_payload = {
            'instructions': (
                'Normalize each affiliation below. Return a JSON object of the form '
                '{"results": [{"id": <int>, "institution": <str|null>, '
                '"city": <str|null>, "country": <str|null>}, ...]} with exactly one '
                'entry per input id.'
            ),
            'affiliations': [{'id': i, 'text': text} for i, text in enumerate(batch)],
        }
        messages = [
            {'role': 'system', 'content': _SYSTEM_PROMPT},
            {'role': 'user', 'content': json.dumps(user_payload)},
        ]
        try:
            try:
                response = _create(messages, send_reasoning)
            except Exception:
                if not send_reasoning:
                    raise
                # Endpoint/model may not support reasoning_effort; disable and retry.
                send_reasoning = False
                response = _create(messages, False)
            content = response.choices[0].message.content
            parsed = json.loads(content)
            for item in parsed.get('results', []):
                idx = item.get('id')
                if not isinstance(idx, int) or not (0 <= idx < len(batch)):
                    continue
                result[batch[idx]] = _candidate_queries(item.get('institution'), item.get('city'), item.get('country'))
        except Exception as e:
            # A failed batch leaves its members as None; we simply skip them.
            print('[Warning!] LLM normalization failed for a batch of %d affiliations: %s' % (len(batch), e))
            continue

    return result
