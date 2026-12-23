"""Unit tests for the Parent & Link rules and column geometry."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core.parenting import is_same_or_descendant, parent_targets
from addon_ae_timeline.ui.layout import layer_row_bottoms, parent_box_rect, pickwhip_rect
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
