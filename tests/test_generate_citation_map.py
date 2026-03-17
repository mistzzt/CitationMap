import importlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch


def load_citation_map_module():
    sys.modules.pop("citation_map", None)
    sys.modules.pop("citation_map.citation_map", None)

    scholarly_support = types.ModuleType("citation_map.scholarly_support")
    scholarly_support.get_citing_author_ids_and_citing_papers = lambda *args, **kwargs: []
    scholarly_support.get_organization_name = lambda *args, **kwargs: ""
    scholarly_support.NO_AUTHOR_FOUND_STR = "No_author_found"
    scholarly_support.KNOWN_AFFILIATION_DICT = {}
    sys.modules["citation_map.scholarly_support"] = scholarly_support

    return importlib.import_module("citation_map.citation_map")


class GenerateCitationMapIncrementalCacheTest(unittest.TestCase):
    def test_affiliation_lookup_uses_single_process_and_strategy_cache(self):
        citation_map_module = load_citation_map_module()
        author_tuples = [("author-1", "citing paper", "cited paper")]
        affiliation_tuples = [("Alice", "citing paper", "cited paper", "Example University")]

        for affiliation_conservative, expected_filename in (
            (True, "affiliation_lookup_cache_conservative.pkl"),
            (False, "affiliation_lookup_cache_aggressive.pkl"),
        ):
            with self.subTest(affiliation_conservative=affiliation_conservative):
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
                self.assertEqual(kwargs["num_processes"], 1)
                self.assertEqual(kwargs["affiliation_conservative"], affiliation_conservative)
                self.assertEqual(
                    kwargs["incremental_cache_path"],
                    f"cache-root/scholar-123/{expected_filename}",
                )
                self.assertIn(
                    unittest.mock.call(
                        affiliation_tuples,
                        "cache-root/scholar-123/author_paper_affiliation_tuple_list.pkl",
                    ),
                    save_cache.call_args_list,
                )

    def test_full_list_affiliation_cache_load_path_is_unchanged(self):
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

        self.assertEqual(
            load_cache.call_args_list,
            [unittest.mock.call(author_cache_path), unittest.mock.call(affiliation_cache_path)],
        )
        find_authors.assert_not_called()
        find_affiliations.assert_not_called()


if __name__ == "__main__":
    unittest.main()
