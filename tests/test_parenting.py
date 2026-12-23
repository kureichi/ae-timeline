"""Unit tests for the Parent & Link rules and column geometry."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core.parenting import is_same_or_descendant, parent_menu_entries, parent_targets
from addon_ae_timeline.ui.layout import (
    Rect,
    dropdown_menu,
    layer_row_bottoms,
    parent_box_rect,
    pickwhip_rect,
)
from addon_ae_timeline.ui.theme import AETheme

ORDER = ["E", "D", "C", "B", "A"]


class TestParentTargets(unittest.TestCase):
    def test_selected_source_changes_whole_selection_in_timeline_order(self) -> None:
        self.assertEqual(parent_targets("A", {"A", "B"}, ORDER), ["B", "A"])

    def test_unselected_source_changes_only_itself(self) -> None:
        self.assertEqual(parent_targets("D", {"A", "B"}, ORDER), ["D"])

    def test_descendants_cannot_become_parent(self) -> None:
        root = NS(parent=None)
        child = NS(parent=root)
        grandchild = NS(parent=child)
        self.assertTrue(is_same_or_descendant(root, root))
        self.assertTrue(is_same_or_descendant(grandchild, root))
        self.assertFalse(is_same_or_descendant(root, grandchild))


class TestParentMenu(unittest.TestCase):
    def test_entries_disable_the_layer_and_its_children(self) -> None:
        root = NS(name="Root", parent=None)
        child = NS(name="Child", parent=root)
        self.assertEqual(
            parent_menu_entries([child, root], root),
            [("None", "", True), ("1. Child", "Child", False), ("2. Root", "Root", False)],
        )

    def test_menu_never_covers_its_box(self) -> None:
        for anchor_y in (20.0, 200.0, 500.0):
            anchor = Rect(100.0, anchor_y, 80.0, 16.0)
            panel = dropdown_menu(anchor, 60, 150.0, 800.0, 600.0).panel
            self.assertTrue(panel.top < anchor.y or panel.y > anchor.top)
            self.assertGreaterEqual(panel.y, 0.0)
            self.assertLessEqual(panel.top, 600.0)

    def test_scrolling_reaches_the_last_entry(self) -> None:
        anchor = Rect(100.0, 300.0, 80.0, 16.0)
        menu = dropdown_menu(anchor, 60, 150.0, 800.0, 600.0, scroll=1e6)
        last = menu.items[-1]
        self.assertEqual(menu.item_at(last.x + 5.0, last.y + 5.0), 59)


class TestParentColumn(unittest.TestCase):
    def test_pick_whip_and_dropdown_fit_the_column_without_overlap(self) -> None:
        icon, box = pickwhip_rect(500.0, 0.0), parent_box_rect(500.0, 0.0)
        self.assertGreaterEqual(icon.x, 500.0 - AETheme.PARENT_COL_WIDTH)
        self.assertLess(icon.right, box.x)
        self.assertLessEqual(box.right, 500.0)

    def test_row_bottoms_skip_expanded_property_rows(self) -> None:
        layers = [NS(expanded=True, properties=("a", "b")), NS(expanded=False, properties=())]
        first = 100.0 - AETheme.ROW_HEIGHT
        second = first - 2 * AETheme.SUB_ROW_HEIGHT - AETheme.ROW_HEIGHT
        self.assertEqual(layer_row_bottoms(layers, 100.0), [first, second])


if __name__ == "__main__":
    unittest.main()
