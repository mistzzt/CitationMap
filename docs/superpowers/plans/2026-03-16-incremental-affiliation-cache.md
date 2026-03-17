# Incremental Affiliation Cache Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make affiliation lookups crash-resilient by caching each successful result incrementally so the pipeline can resume after failures.

**Architecture:** Add a per-author pickle-based cache inside `find_all_citing_affiliations` that saves after each successful scholarly lookup. The caller (`generate_citation_map`) computes the cache path including the strategy name. Multiprocessing is removed from the affiliation step.

**Tech Stack:** Python, pickle (existing dependency)

**Spec:** `docs/superpowers/specs/2026-03-16-incremental-affiliation-cache-design.md`

---

## Chunk 1: Implementation

There is no test suite in this project, so the plan skips TDD steps and focuses on the code changes + manual verification.

### Task 1: Modify `find_all_citing_affiliations`

**Files:**
- Modify: `citation_map/citation_map.py:65-91`

- [ ] **Step 1: Add assertion and remove multiprocessing branch**

  Add `assert num_processes == 1` at the top of `find_all_citing_affiliations`. Remove the `if num_processes > 1` branch (the `Pool` block at lines 77-81). Add `incremental_cache_path: Optional[str] = None` parameter.

- [ ] **Step 2: Add cache load at start of function**

  After selecting the strategy function, load the cache dict from `incremental_cache_path` if the path is set and the file exists. Otherwise start with `{}`.

- [ ] **Step 3: Add cache check + error handling in the loop**

  In the single-process loop (lines 83-87):
  - Extract `citing_author_id` from the tuple (index 0)
  - If `citing_author_id` is in cache: reconstruct result from cached `(name, affiliation)` + current paper titles, or `None` if cached as `None`. Append to results.
  - If not in cache: wrap the `__affiliations_from_authors` call in try/except. On success, extract `(name, affiliation)` from the result, store in cache dict, save cache pickle, append result. On exception, print warning with author ID, skip, continue.

- [ ] **Step 4: Commit**

  `git commit -m "feat: add incremental per-author affiliation cache"`

---

### Task 2: Modify `generate_citation_map`

**Files:**
- Modify: `citation_map/citation_map.py:502-514`

- [ ] **Step 1: Compute incremental cache path and pass to `find_all_citing_affiliations`**

  At lines 502-505 where the affiliation cache path is computed, also compute the incremental cache path:
  - `affiliation_lookup_cache_conservative.pkl` or `affiliation_lookup_cache_aggressive.pkl` based on `affiliation_conservative`
  - Pass it as `incremental_cache_path` to `find_all_citing_affiliations`
  - Hardcode `num_processes=1` in the call (line 513), ignoring the user-provided value for this step

- [ ] **Step 2: Commit**

  `git commit -m "feat: wire incremental cache path into generate_citation_map"`

---

### Task 3: Manual verification

- [ ] **Step 1: Run the demo to verify no import/syntax errors**

  `uv run python demo/demo.py` — this will start the pipeline. Verify it gets past the affiliation step without errors. Can cancel early once you see affiliations being processed.

- [ ] **Step 2: Verify cache file is created**

  Check that `cache/{scholar_id}/affiliation_lookup_cache_aggressive.pkl` (or conservative) exists after a few successful lookups.

- [ ] **Step 3: Verify resume works**

  Kill and re-run. Confirm that cached authors are skipped (the progress bar should advance quickly past already-cached entries).

- [ ] **Step 4: Commit any fixes if needed**
