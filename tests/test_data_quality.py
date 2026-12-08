import unittest
from datetime import date

from server.build_db import flags_of
from server.data_quality import (
    classify_milk_source,
    expired_on,
    merge_list_and_detail,
    newest_record,
)


class DataQualityTests(unittest.TestCase):
    def test_expiry_uses_supplied_dynamic_date(self):
        self.assertFalse(expired_on("2026-12-08", "有效", date(2026, 12, 8)))
        self.assertTrue(expired_on("2026-12-07", "有效", date(2026, 12, 8)))
        self.assertFalse(expired_on("2026-12-07", "注销", date(2026, 12, 8)))

    def test_newest_source_record_wins(self):
        old = {"detail": {"infosharTime": "2026-01-01 00:00:00", "zczzt": "有效"}}
        new = {"detail": {"infosharTime": "2026-02-01 00:00:00", "zczzt": "注销"}}
        self.assertIs(newest_record([new, old]), new)

    def test_older_detail_does_not_overwrite_list_status(self):
        listing = {"infosharTime": "2026-02-01 00:00:00", "zczzt": "注销", "pfcpmc": "新版"}
        detail = {"source_updated_at": "2026-01-01 00:00:00", "detail": {
            "infosharTime": "2026-01-01 00:00:00", "zczzt": "有效", "pfcpmc": "旧版", "elments": []
        }}
        merged, _, winner = merge_list_and_detail(listing, detail)
        self.assertEqual("list", winner)
        self.assertEqual("注销", merged["zczzt"])
        self.assertEqual("新版", merged["pfcpmc"])

    def test_milk_source_is_not_inferred_from_any_yang_character(self):
        self.assertEqual("unknown", classify_milk_source("朵拉小羊婴儿配方粉")[0])
        self.assertEqual("goat", classify_milk_source("山羊乳婴儿配方粉")[0])
        self.assertEqual("mixed", classify_milk_source("牛乳与羊乳混合配方")[0])

    def test_ambiguous_terms_are_not_positive_matches(self):
        self.assertEqual("unknown", classify_milk_source("脱脂乳粉")[0])
        flags = flags_of([{"xm": "聚葡萄糖"}, {"xm": "DHA占总脂肪酸%"}],
                         {"bz": "乳铁蛋白"})
        self.assertEqual(["聚葡萄糖"], flags)

    def test_equal_source_times_preserve_current_list_status(self):
        listing = {"infosharTime": "2026-02-01", "zczzt": "注销"}
        detail = {"detail": {"infosharTime": "2026-02-01", "zczzt": "有效", "elments": []}}
        merged, _, winner = merge_list_and_detail(listing, detail)
        self.assertEqual(("注销", "list"), (merged["zczzt"], winner))


if __name__ == "__main__":
    unittest.main()
