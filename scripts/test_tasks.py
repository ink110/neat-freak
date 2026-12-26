import unittest
from audit import task_list


class Tasks(unittest.TestCase):
    def test_all_actionable(self):
        rows = [{"severity": "warning", "code": "LINK", "path": "example.md",
                 "detail": f"{i}\nline", "suggestion": "Review"} for i in range(10)]
        tasks = task_list({"findings": rows + [{"severity": "info"}]})
        self.assertEqual(tasks.count("- [ ]"), 10)
        self.assertIn("9 line → Review", tasks)

    def test_empty(self):
        self.assertIn("没有", task_list({"findings": []}))


if __name__ == "__main__":
    unittest.main()
