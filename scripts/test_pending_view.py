"""Exercise the dashboard's remaining-work projection with synthetic data only."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node is needed for dashboard tests")
class PendingViewTest(unittest.TestCase):
    def test_desktop_estimates_separate_unselected_suggestions(self):
        root = Path(__file__).resolve().parents[1]
        cases = """
const assert = require('node:assert/strict');
const initial = desktopEstimate(32, 0, 24, false);
assert.equal(initial.remaining, 8);
assert.match(initial.note, /尚未选择/);
const cache = desktopEstimate(32, 1, 24, true);
assert.equal(cache.remaining, 31);
assert.match(cache.note, /再归类 24 项可剩 7 项/);
assert.equal(desktopEstimate(32, 0, 24, true).remaining, 32);  // only keep
assert.equal(desktopEstimate(32, 24, 0, true).remaining, 8);
assert.equal(desktopEstimate(32, 25, 0, true).remaining, 7);
assert.equal(desktopEstimate(32, 23, 1, true).remaining, 9);
assert.equal(desktopEstimate(0, 0, 0, false).remaining, 0);
"""
        for script in ("scripts/review_ui/dashboard.js", "docs/demo.html"):
            with self.subTest(script=script):
                source = (root / script).read_text(encoding="utf-8")
                fn = re.search(
                    r"^function desktopEstimate\(.*?^\}",
                    source,
                    re.MULTILINE | re.DOTALL,
                )
                self.assertIsNotNone(fn)
                result = subprocess.run(
                    ["node", "-"],
                    input=fn[0] + cases,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_card_decisions(self):
        source = (Path(__file__).parent / "review_ui/dashboard.js").read_text(
            encoding="utf-8"
        )
        fn = re.search(
            r"^function cardDecision\(.*?^\}", source, re.MULTILINE | re.DOTALL
        )
        self.assertIsNotNone(fn)
        cases = """
const assert = require('node:assert/strict');
const one = [{id: 'a'}], group = [...one, {id: 'b'}, {id: 'c'}];
const plan = new Map(), selected = new Set();
assert.equal(cardDecision(one, plan, selected), null);
selected.add('a');
assert.equal(cardDecision(one, plan, selected).text, '已勾选');
selected.clear();
for (const action of ['move', 'merge', 'keep', 'trash', 'delete']) {
  plan.set('a', {action});
  assert.equal(cardDecision(one, plan, selected).tone, action);
}
plan.set('a', {action: 'keep'});
plan.set('b', {action: 'delete'});
selected.add('c');
const mark = cardDecision(group, plan, selected);
assert.equal(mark.text, '待永久删除 1/3');
assert.match(mark.extra, /保留 1 项/);
assert.match(mark.extra, /另勾选 1 项/);
assert.equal(cardDecision(one, plan, selected).tone, 'keep');
plan.clear();
assert.equal(cardDecision(one, plan, selected), null);
assert.equal(cardDecision(one, plan, selected, {action:'trash'}).text, '随上级 · 待移到废纸篓');
"""
        result = subprocess.run(
            ["node", "-"],
            input=fn[0] + cases,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_remaining_items_and_charts(self):
        script = Path(__file__).parent / "review_ui" / "dashboard.js"
        source = script.read_text(encoding="utf-8")
        fn = re.search(
            r"^function pendingView\(data, done\) \{.*?^\}",
            source,
            re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(fn, "Expected a standalone pendingView(data, done)")
        cases = """
const assert = require('node:assert/strict');
const file = (id, size) => ({id, path: '/Desktop/' + id, size, type: 'file', tags: ['main']});
const data = {
  items: [
    {...file('project', 90), type: 'dir', count: 2},
    file('project/a', 60), file('project/b', 30),
    file('a', 20), file('b', 12), file('c', 8),
  ],
  charts: {
    total: 130,
    space: [
      {label: '工程', ids: ['project'], bytes: 90, files: 2},
      {label: '文稿', ids: ['a', 'b', 'c'], bytes: 40, files: 3},
    ],
    desktop: {
      label: '桌面', count: 4, ids: ['project', 'a', 'b', 'c'],
      groups: [{label: '文稿', ids: ['a', 'b', 'c']}],
    },
  },
};
const original = JSON.stringify(data);
function check(ids, bytes, icons) {
  const done = new Set(ids);
  const {items, charts} = pendingView(data, done);
  const {space, desktop} = charts;
  assert.equal(JSON.stringify(data), original, 'The scan must stay immutable');
  assert.deepEqual(items.map(x => x.id).sort(), data.items.map(x => x.id).filter(id => !done.has(id)).sort());
  assert.equal(charts.total, bytes);
  assert.equal(space.reduce((n, x) => n + x.bytes, 0), bytes);
  assert.equal(desktop.count, icons);
  assert.deepEqual(desktop.ids, data.charts.desktop.ids.filter(id => !done.has(id)));
  for (const g of [...space, ...desktop.groups]) {
    assert.ok(g.ids.every(id => !done.has(id)), 'Completed ID still in ' + g.label);
  }
  return {items, space, groups: desktop.groups};
}
check([], 130, 4);
const partial = check(['a'], 110, 3);
assert.deepEqual(partial.groups.map(g => g.ids), [['b', 'c']]);
assert.equal(partial.space.find(g => g.label === '文稿').bytes, 20);
const finished = check(['a', 'b', 'c'], 90, 1);
assert.deepEqual(finished.groups, []);
assert.deepEqual(finished.space.map(g => g.label), ['工程']);
const nested = check(['project/a'], 70, 4);
assert.equal(nested.space.find(g => g.label === '工程').bytes, 30);
assert.equal(nested.items.find(x => x.id === 'project').size, 30);
const folder = check(['project', 'project/a', 'project/b'], 40, 3);
assert.deepEqual(folder.space.map(g => g.label), ['文稿']);
const empty = check(data.items.map(x => x.id), 0, 0);
assert.deepEqual(empty, {items: [], space: [], groups: []});
// A named slice may be removed while its parent is included in other content.
const split = structuredClone(data);
split.charts.space = [
  {label: '片段', ids: ['project/a'], bytes: 60, files: 1},
  {label: '其他', ids: ['project/b', 'a', 'b', 'c'], other: true, bytes: 70, files: 4},
];
const view = pendingView(split, new Set(['project', 'project/a', 'project/b']));
assert.equal(view.charts.total, 40);
assert.deepEqual(view.charts.space[0].ids, ['a', 'b', 'c']);
assert.equal(view.charts.space[0].files, 3);
"""
        result = subprocess.run(
            ["node", "-"],
            input=fn[0] + cases,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
