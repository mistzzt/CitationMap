import importlib
import sys
import types
from unittest.mock import MagicMock, call, patch


def load_citation_map_module():
    sys.modules.pop("citation_map", None)
    sys.modules.pop("citation_map.citation_map", None)

    scholarly_support = types.ModuleType("citation_map.scholarly_support")
    scholarly_support.get_author_profile_soup = lambda *args, **kwargs: None
    scholarly_support.get_citing_author_ids_and_citing_papers = lambda *args, **kwargs: []
    scholarly_support.get_organization_name = lambda *args, **kwargs: ""
    scholarly_support.NO_AUTHOR_FOUND_STR = "No_author_found"
    scholarly_support.KNOWN_AFFILIATION_DICT = {}
    sys.modules["citation_map.scholarly_support"] = scholarly_support

    return importlib.import_module("citation_map.citation_map")


import pytest


def test_load_author_profile_uses_browser_via_get_author_profile_soup():
    citation_map_module = load_citation_map_module()
    fake_soup = MagicMock()
    expected_author = {"scholar_id": "scholar-123", "filled": ["basics"]}

    with (
        patch.object(
            citation_map_module,
            "get_author_profile_soup",
            return_value=fake_soup,
        ) as get_soup,
        patch.object(
            citation_map_module,
            "_fill_author_from_soup",
            return_value=expected_author,
        ) as fill_from_soup,
    ):
        author = citation_map_module._load_author_profile("scholar-123", sections=["basics"])

    assert author == expected_author
    get_soup.assert_called_once_with("scholar-123")
    fill_from_soup.assert_called_once_with("scholar-123", fake_soup, sections=["basics"])


@pytest.mark.parametrize(
    "affiliation_conservative, expected_filename",
    [
        (True, "affiliation_lookup_cache_conservative.pkl"),
        (False, "affiliation_lookup_cache_aggressive.pkl"),
    ],
)
def test_affiliation_lookup_uses_single_process_and_strategy_cache(affiliation_conservative, expected_filename):
    citation_map_module = load_citation_map_module()
    author_tuples = [("author-1", "citing paper", "cited paper")]
    affiliation_tuples = [("Alice", "citing paper", "cited paper", "Example University")]

    fake_map = MagicMock()
    with (
        patch.object(citation_map_module.os.path, "exists", return_value=False),
        patch.object(citation_map_module, "find_all_citing_authors", return_value=author_tuples),
        patch.object(citation_map_module, "find_all_citing_affiliations", return_value=affiliation_tuples) as find_affiliations,
        patch.object(citation_map_module, "affiliation_text_to_geocode", return_value=[]),
        patch.object(citation_map_module, "export_dict_to_csv"),
        patch.object(citation_map_module, "create_map", return_value=fake_map),
        patch.object(citation_map_module, "count_citation_stats", return_value=(1, 1, 1)),
        patch.object(citation_map_module, "save_cache") as save_cache,
    ):
        citation_map_module.generate_citation_map(
            scholar_id="scholar-123",
            output_path="out.html",
            csv_output_path="out.csv",
            cache_folder="cache-root",
            affiliation_conservative=affiliation_conservative,
            num_processes=8,
            print_citing_affiliations=False,
        )

    _, kwargs = find_affiliations.call_args
    assert kwargs["num_processes"] == 1
    assert kwargs["affiliation_conservative"] == affiliation_conservative
    assert kwargs["incremental_cache_path"] == f"cache-root/scholar-123/{expected_filename}"
    assert call(
        affiliation_tuples,
        "cache-root/scholar-123/author_paper_affiliation_tuple_list.pkl",
    ) in save_cache.call_args_list


def test_full_list_affiliation_cache_load_path_is_unchanged():
    citation_map_module = load_citation_map_module()
    cached_author_tuples = [("author-1", "citing paper", "cited paper")]
    cached_affiliation_tuples = [("Alice", "citing paper", "cited paper", "Example University")]
    author_cache_path = "cache-root/scholar-123/all_citing_author_paper_tuple_list.pkl"
    affiliation_cache_path = "cache-root/scholar-123/author_paper_affiliation_tuple_list.pkl"

    def fake_exists(path):
        return path in {author_cache_path, affiliation_cache_path}

    fake_map = MagicMock()
    with (
        patch.object(citation_map_module.os.path, "exists", side_effect=fake_exists),
        patch.object(citation_map_module, "load_cache", side_effect=[cached_author_tuples, cached_affiliation_tuples]) as load_cache,
        patch.object(citation_map_module, "find_all_citing_authors") as find_authors,
        patch.object(citation_map_module, "find_all_citing_affiliations") as find_affiliations,
        patch.object(citation_map_module, "affiliation_text_to_geocode", return_value=[]),
        patch.object(citation_map_module, "export_dict_to_csv"),
        patch.object(citation_map_module, "create_map", return_value=fake_map),
        patch.object(citation_map_module, "count_citation_stats", return_value=(1, 1, 1)),
    ):
        citation_map_module.generate_citation_map(
            scholar_id="scholar-123",
            output_path="out.html",
            csv_output_path="out.csv",
            cache_folder="cache-root",
            affiliation_conservative=False,
            num_processes=8,
            print_citing_affiliations=False,
        )

    assert load_cache.call_args_list == [
        call(author_cache_path),
        call(affiliation_cache_path),
    ]
    find_authors.assert_not_called()
    find_affiliations.assert_not_called()
