import unittest
from unittest import mock

from bookish_pkg.tui.theme import Theme
from bookish_pkg.tui.widgets import Label, ListBox, Panel, Rect, StatusBar, StatusItem


class FakeTheme:
    def get(self, name, default=0):
        return 0


class TestWidgets(unittest.TestCase):
    def _stdscr(self, height=24, width=80):
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (height, width)
        return stdscr

    def test_panel_draws_rounded_borders(self):
        stdscr = self._stdscr()
        Panel(Rect(1, 2, 12, 5), title="Prueba").draw(stdscr, FakeTheme())

        calls = [call.args for call in stdscr.addstr.call_args_list]
        top = [args for args in calls if args[0] == 2 and args[1] == 1]
        bottom = [args for args in calls if args[0] == 6 and args[1] == 1]

        self.assertTrue(any(str(args[2]).startswith("╭") for args in top))
        self.assertTrue(any(str(args[2]).startswith("╰") for args in bottom))
        self.assertTrue(
            any("Prueba" in str(args[2]) for args in calls),
            "El título del panel debe dibujarse",
        )

    def test_label_truncates_long_text(self):
        stdscr = self._stdscr()
        Label(Rect(0, 0, 5, 1), "abcdefgh").draw(stdscr, FakeTheme())

        texts = [str(call.args[2]) for call in stdscr.addstr.call_args_list]
        self.assertIn("abcd…", texts)

    def test_listbox_scrolls_to_selected_item(self):
        stdscr = self._stdscr()
        box = ListBox(Rect(0, 0, 20, 2), ["a", "b", "c", "d", "e"], selected=4)
        box.draw(stdscr, FakeTheme())

        texts = [str(call.args[2]) for call in stdscr.addstr.call_args_list]
        joined = "\n".join(texts)
        self.assertIn("d", joined)
        self.assertIn("e", joined)
        self.assertNotIn("  a", joined)
        self.assertEqual(box.scroll_offset, 3)

    def test_status_bar_renders_key_hints(self):
        stdscr = self._stdscr()
        bar = StatusBar(
            Rect(0, 23, 80, 1),
            [StatusItem("Q", "Salir"), StatusItem("Enter", "Abrir")],
        )
        bar.draw(stdscr, FakeTheme())

        texts = [str(call.args[2]) for call in stdscr.addstr.call_args_list]
        joined = "".join(texts)
        self.assertIn("[Q]", joined)
        self.assertIn("Salir", joined)
        self.assertIn("[Enter]", joined)

    def test_theme_monochrome_fallback(self):
        theme = Theme()
        theme._init_monochrome()

        self.assertTrue(theme.get("primary_bold"))
        self.assertTrue(theme.get("muted"))
        self.assertTrue(theme.get("highlight"))


if __name__ == "__main__":
    unittest.main()
