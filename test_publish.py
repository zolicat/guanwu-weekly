import unittest
from publish import dt, ZONE, period, merge, parse, picture

class Weekly(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(period(dt.datetime(2026,12,20,18,0,tzinfo=ZONE)), "2026-12-20")
        self.assertEqual(period(dt.datetime(2026,12,20,18,1,tzinfo=ZONE)), "2026-12-27")
        self.assertEqual(period(dt.datetime(2026,12,31,23,tzinfo=ZONE)), "2027-01-03")
    def test_update_and_archive(self):
        now=dt.datetime(2026,12,20,18,0,tzinfo=ZONE)
        data={"issues":{},"upcoming":[]}
        for week in range(11):
            t=now+dt.timedelta(weeks=week)
            row=lambda i: dict(id=str(week)+"-"+str(i),area="arch",images=[],at=int(t.timestamp()*1000),title="Light "+str(week),tags="")
            rows=[row(1),row(2),row(1)]
            merge(data,rows,t-dt.timedelta(seconds=1))
            self.assertEqual(len(data["issues"]),week)
            merge(data,rows,t)
            merge(data,[row(3)],t)
            self.assertEqual(len(data["issues"]),week+1)
            self.assertEqual(len(data["issues"][period(t)]["entries"]),2)
        self.assertEqual(len({ed["title"] for ed in data["issues"].values()}),11)
        self.assertEqual(data["issues"]["2026-12-20"]["entries"][0]["id"],"0-1")
    def test_external(self):
        with self.assertRaises(ValueError):parse(1,b"<!DOCTYPE rss>")
        self.assertFalse(picture("https://design-milk.com.example.org/images/pic.jpg"))
        self.assertFalse(picture("https://design-milk.com/images/pic.jpg?code=private"))
        self.assertTrue(picture("https://static-2026.dezeen.com/uploads/1.jpg"))
