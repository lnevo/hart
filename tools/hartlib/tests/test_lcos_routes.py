import unittest

from hartlib.lcos_routes import lcos_area_warnings, lcos_parent, lcos_route_problems, main_upper_areas
from hartlib.lcos_nodes import LcosNode
from hartlib.railroad_facts import Level


def nodes(*rows: tuple[Level, str, int]) -> list[LcosNode]:
    return [LcosNode(i, level, area, node) for i, (level, area, node) in enumerate(rows, 2)]


class Routes(unittest.TestCase):
    def test_a_parent_is_the_address_without_its_first_digit(self) -> None:
        self.assertEqual((lcos_parent(43), lcos_parent(3), lcos_parent(153)), (3, 0, 53))

    def test_a_node_is_a_radio_route(self) -> None:
        got = lcos_route_problems(
            nodes(
                (1, "Helix", 0),
                (2, "North", 2),
                (2, "North", 36),
                (2, "West", 12345),
                (3, "West", 152),
                (3, "North", 42),
            )
        )
        self.assertEqual(len(got), 3, got)
        self.assertIn("node 36 is not an LCOS route", got[0])
        self.assertIn("node 12345 is not an LCOS route", got[1])
        self.assertIn("node 152 hangs from node 52, which is not listed", got[2])

    def test_a_child_away_from_its_parents_area_is_a_warning(self) -> None:
        listed = nodes((1, "Helix", 0), (1, "North", 2), (3, "North", 22), (3, "Peninsula", 4))
        self.assertEqual(lcos_area_warnings(listed), [])
        got = lcos_area_warnings(nodes((1, "Helix", 0), (1, "North", 2), (3, "West", 22)))
        self.assertEqual(len(got), 1, got)
        self.assertIn("node 22 is in West, its parent 02 in North", got[0])

    def test_staging_nodes_serve_no_main_or_upper_area(self) -> None:
        self.assertEqual(
            main_upper_areas(nodes((1, "Attic", 15), (2, "North", 42), (3, "West", 23))), {"North", "West"}
        )


if __name__ == "__main__":
    unittest.main()
