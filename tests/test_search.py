import unittest

from src.crawler.search import CentreSearch


def school(name, region=None, district=None):
    return {"name": name, "url": "u", "region": region, "district": district}


SEARCH = CentreSearch(
    {
        "PS0101001": school("MUUNGANO PRIMARY SCHOOL", "ARUSHA", "MERU"),
        "PS0601001": school("MUUNGANO PRIMARY SCHOOL", "KIGOMA", "KASULU TC"),
        "PS0602001": school("MUUNGANO PRIMARY SCHOOL", "KIGOMA", "KIBONDO"),
        "PS0601002": school("KIGOMA PRIMARY SCHOOL", "KIGOMA", "KASULU TC"),
        "S0101": {"name": "S0101 AZANIA SCHOOL", "url": "u"},
    }
)


class SearchTests(unittest.TestCase):
    def codes(self, query):
        return [s["index"] for s in SEARCH.search(query, max_results=10)]

    def test_schools_that_share_a_name_are_all_returned(self):
        self.assertEqual(
            self.codes("MUUNGANO")[:3], ["PS0101001", "PS0601001", "PS0602001"]
        )

    def test_region_or_district_ranks_schools_there_first(self):
        self.assertEqual(self.codes("Muungano Kibondo")[0], "PS0602001")
        self.assertEqual(
            set(self.codes("muungano kigoma")[:2]), {"PS0601001", "PS0602001"}
        )
        self.assertEqual(self.codes("Kigoma")[0], "PS0601002")

    def test_school_code_finds_exactly_that_school(self):
        self.assertEqual(self.codes("ps0601002"), ["PS0601002"])
        self.assertEqual(self.codes("s 0101"), ["S0101"])


if __name__ == "__main__":
    unittest.main()
