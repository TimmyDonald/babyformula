import unittest
from server.data_quality import classify_milk_source,resolve_milk_source
class MilkTests(unittest.TestCase):
 def test_neutral(self):
  for s in ('普通奶粉','牦牛奶','全脂乳粉','乳清蛋白','脱脂乳粉','蒙牛乳业','牛磺酸'):
   self.assertEqual('unknown', classify_milk_source(s)[0])
 def test_source(self):
  labels={'sample':dict(name='测试婴儿奶粉',stage=1,approved='2025',expires='2030',kind='cow',basis='测试')}
  def kind(name='测试婴儿奶粉',stage=1,end='2030'):
   return resolve_milk_source('sample',name,'',stage,'2025',end,labels)[0]
  self.assertEqual(kind(),'cow')
  self.assertEqual(kind(stage=2),'unknown')
  self.assertEqual(kind(end='2026'),'unknown')
  self.assertEqual(kind(name='其他奶粉'),'unknown')
  labels['sample'].update(kind='mixed',name='羊奶粉')
  self.assertEqual(kind('羊奶粉'),'mixed')
  labels['sample'].update(kind='cow')
  self.assertEqual(kind('羊奶粉'),'unknown')
