import unittest
from server.milk_evidence import assess, species
from scripts.refresh_labels import parse_page

class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.p = dict(reg="国食注字YP00000000", product_name="样品婴儿奶粉", food_name="婴儿奶粉",
                      stage=1, approve_date="2024-01-01", valid_until="2029-01-01")
        self.page = dict(reg=self.p["reg"], name=self.p["product_name"], stage=1, approved="2024-01-01",
                         expires="2029-01-01", label_date="2026-01-01", base="牛奶基", items=[["生牛乳","乳基"]])

    def test_source(self):
        self.assertEqual(assess(self.p,self.page)[:3],("matched","ingredient","cow"))
        for name in ["牛磺酸","牛乳过敏者慎用","不含牛奶","脱脂乳粉"]:
            self.assertEqual(species(name),"")
        self.assertEqual(species("全脂牦牛乳粉"),"牦牛")

    def test_reject_wrong_version(self):
        for field,other in [("name","其他"),("stage",2),("approved","2023-01-01"),
                            ("expires","2030-01-01"),("label_date","2030-01-01")]:
            self.assertEqual(assess(self.p,dict(self.page,**{field:other}))[0],"version_mismatch")

    def test_mixed_and_conflicts(self):
        self.page["items"].append(["脱盐羊乳清粉","乳清"])
        self.assertEqual(assess(self.p,self.page)[2],"mixed")
        self.page["items"].pop(0)
        self.assertEqual(assess(self.p,self.page)[2],"unknown")

    def test_missing(self):
        self.assertEqual(assess(self.p,None)[0],"no_page")
        self.assertEqual(assess(self.p,dict(self.page,items=[]))[0],"no_ingredients")
        self.assertEqual(assess(self.p,dict(self.page,items=[["乳糖","糖"]]))[1],"base_only")

    def test_partial_table_rejected(self):
        with self.assertRaisesRegex(ValueError,"incomplete"):
            parse_page('<tr><td>配方注册号</td><td>国食注字YP00000000</td></tr><h2 id="配料表">配料表</h2>共 2 项。<tr><td>1</td><td>乳糖</td><td>糖</td></tr>',"yp00000000")

    def test_no_ingredients_does_not_cross_into_nutrition_table(self):
        page = ('<tr><td>配方注册号</td><td>国食注字YP00000000</td></tr>'
                '<tr><td>产品名称</td><td>样品</td></tr><tr><td>段位</td><td>1段</td></tr>'
                '<h2 id="配料表">配料表</h2><p>本页未收录</p>'
                '<h2 id="营养">营养成分表</h2><tr><td>1</td><td>蛋白质</td><td>克</td></tr>')
        self.assertEqual(parse_page(page,"yp00000000")["items"],[])
