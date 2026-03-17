# Incremental Per-Author Affiliation Cache

## Problem

`find_all_citing_affiliations` crashes mid-loop when Google Scholar rate-limits requests (`MaxTriesExceededException`). The existing affiliation cache (`author_paper_affiliation_tuple_list.pkl`) is all-or-nothing — saved only after the entire loop completes — so all progress is lost on crash.

## Solution

Add a per-author incremental cache that persists each successful affiliation lookup immediately, allowing the pipeline to resume from where it left off.

## Design

### Cache file

`cache/{scholar_id}/affiliation_lookup_cache_{strategy}.pkl` where `{strategy}` is `conservative` or `aggressive`.

The file contains a `dict[str, Optional[tuple[str, str]]]` mapping `citing_author_id` to `(author_name, affiliation_string)` or `None`. Paper titles are NOT cached — they are loop-iteration-specific context, not properties of the author. The full result tuple is reconstructed in the loop by combining the cached `(name, affiliation)` with the current iteration's `(citing_paper_title, cited_paper_title)`.

The cache must be strategy-aware because the conservative path reads the `organization` field while the aggressive path reads `affiliation` — different fields producing different results for the same author.

### Changes to `find_all_citing_affiliations`

1. **New parameter**: `incremental_cache_path: Optional[str]` — the caller computes the full path; this function does not know about folder layout.
2. **Assertion**: `assert num_processes == 1` — multiprocessing is not supported for affiliation lookups.
3. **Load cache**: Load existing cache dict from pickle if `incremental_cache_path` is set and file exists, else empty dict.
4. **Cache check in loop**: Before calling `__affiliations_from_authors`, check if `citing_author_id` is already in the cache dict. If so, reconstruct the result tuple from cached `(name, affiliation)` + current paper titles, and skip the `scholarly` call.
5. **Save after each success**: After each successful `scholarly` call, extract `(author_name, affiliation_string)` from the result, store in cache dict keyed by `citing_author_id`, and re-save pickle.
6. **Error handling**: Wrap the `__affiliations_from_authors` call in try/except. On any exception, print a warning with the author ID, skip, and continue. The skipped author is not cached and will be retried on next run.
7. **Downstream cache unchanged**: After the loop completes, still save the full `author_paper_affiliation_tuple_list.pkl` — existing downstream pipeline is unaffected.

### Changes to `__affiliations_from_authors_*`

No changes. The cache logic wraps the call to these functions from within `find_all_citing_affiliations`.

### Changes to `generate_citation_map`

1. Compute `incremental_cache_path` from `cache_folder`, `scholar_id`, and `affiliation_conservative`, and pass it to `find_all_citing_affiliations`.
2. Always pass `num_processes=1` to `find_all_citing_affiliations` (ignore the user-provided `num_processes` for this step). The user-provided `num_processes` still applies to step 1 (finding citing authors).

### Data flow

```
Loop over (citing_author_id, citing_paper_title, cited_paper_title):
  author_id in cache?
    → cached value is None? → append None to results
    → cached value is (name, affil)? → reconstruct full tuple, append
  author_id not in cache?
    → call __affiliations_from_authors(...)
      success → extract (name, affil), store in cache, save pickle, append to results
      exception → warn, skip, continue (not cached, retried next run)
```

### Files modified

- `citation_map/citation_map.py`: `find_all_citing_affiliations` (add cache logic, assertion, error handling), `generate_citation_map` (compute cache path, always pass num_processes=1 for affiliations)
