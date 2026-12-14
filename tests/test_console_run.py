import unittest

from diplomatic_channel import console_run as cr
from diplomatic_channel.core import Rejected


class FakeUser:
    """Records SendInput calls; only the four user32 entry points we rely on."""

    def __init__(self, hwnd=42, owner=42, foreground=42, renderer='', exact=True, extra=()):
        self.hwnd = hwnd
        self.owner = owner
        self.foreground = foreground
        self.renderer = renderer
        self.exact = exact
        self.extra = extra
        self.events = []
        self.fail_after = None

    def FindWindowW(self, _, title):
        assert title == cr.TITLE
        return self.hwnd if self.exact else 0

    def EnumWindows(self, visit, _):
        if self.hwnd:
            visit(self.hwnd, 0)
        for window, _pid in self.extra:
            visit(window, 0)
        return 1

    def IsWindowVisible(self, _):
        return True

    def GetWindowTextW(self, hwnd, text, size):
        text.value = cr.TITLE + self.renderer
        return len(text.value)

    def titles(self, hwnd):
        return {self.hwnd: self.owner} | dict(self.extra)

    def GetForegroundWindow(self):
        return self.foreground

    def GetWindowThreadProcessId(self, hwnd, pid):
        pid._obj.value = self.titles(hwnd)[hwnd]
        return 1

    def SendInput(self, count, pointer, size):
        assert count == 1
        event = pointer._obj
        if self.fail_after is not None and len(self.events) >= self.fail_after:
            return 0
        self.events.append((event.ki.vk, event.ki.scan, event.ki.flags))
        return 1

    def texts(self):
        # KEYEVENTF_UNICODE carries the character in wScan; wVk must be 0.
        return ''.join(chr(scan) for vk, scan, flags in self.events
                       if flags & cr.UNICODE and not flags & cr.KEYUP)

    def downs(self):
        return [vk for vk, scan, flags in self.events if not flags & cr.KEYUP]


class ConsoleRunTests(unittest.TestCase):
    def make(self, user=None, **kwargs):
        return cr.ConsoleRun(user or FakeUser(), pause=lambda seconds: None, **kwargs)

    def test_command_is_typed_once_between_console_keys(self):
        user = FakeUser()
        self.assertEqual(self.make(user).send(), 42)
        self.assertEqual(user.texts(), 'run dc_reply.txt')
        self.assertEqual(user.downs()[0], cr.VK_CONSOLE)
        self.assertEqual(user.downs()[-1], cr.VK_CONSOLE)
        self.assertEqual(user.downs().count(cr.VK_RETURN), 1)
        self.assertEqual(user.downs().count(cr.VK_CONSOLE), 2)
        self.assertEqual(user.downs().count(cr.VK_BACK), 1)
        self.assertIn(cr.VK_A, user.downs())
        typed = [vk for vk, scan, flags in user.events if flags & cr.UNICODE]
        self.assertEqual(len(typed), 2 * len(cr.COMMAND))

    def test_requires_the_game_window_in_foreground(self):
        user = FakeUser(foreground=7)
        with self.assertRaises(Rejected) as caught:
            self.make(user).send()
        self.assertEqual(caught.exception.args[0], 'not_foreground')
        self.assertEqual(user.events, [])

    def test_requires_expected_process(self):
        user = FakeUser(owner=999)
        with self.assertRaises(Rejected) as caught:
            self.make(user, pid=42).send()
        self.assertEqual(caught.exception.args[0], 'console_unavailable')
        self.assertEqual(user.events, [])

    def test_requires_a_window(self):
        user = FakeUser(hwnd=0)
        with self.assertRaises(Rejected) as caught:
            self.make(user).send()
        self.assertEqual(caught.exception.args[0], 'console_unavailable')
        self.assertEqual(user.events, [])

    def test_refuses_unsafe_command_before_any_input(self):
        for command in ('run dç.txt', 'run dc_reply.txt\n', 'run "x.txt"', '', 'x' * 200):
            user = FakeUser()
            with self.assertRaises(Rejected) as caught:
                self.make(user, command=command)
            self.assertEqual(caught.exception.args[0], 'unsafe_input')
            self.assertEqual(user.events, [])

    def test_send_failure_stops_immediately(self):
        user = FakeUser()
        user.fail_after = 4
        with self.assertRaises(Rejected) as caught:
            self.make(user).send()
        self.assertEqual(caught.exception.args[0], 'bridge_missing')
        self.assertEqual(len(user.events), 4)
        self.assertNotIn(cr.VK_RETURN, user.downs())

    def test_focus_loss_midway_stops_without_executing(self):
        user = FakeUser()
        original = user.SendInput

        def lose_focus(count, pointer, size):
            if len(user.events) >= 4:
                user.foreground = 7
            return original(count, pointer, size)

        user.SendInput = lose_focus
        with self.assertRaises(Rejected) as caught:
            self.make(user).send()
        self.assertEqual(caught.exception.args[0], 'not_foreground')
        self.assertNotIn(cr.VK_RETURN, user.downs())

    def test_closed_window_between_deliveries_types_nothing(self):
        user = FakeUser()
        runner = self.make(user)
        runner.send()
        typed = len(user.events)
        user.hwnd = 0
        with self.assertRaises(Rejected) as caught:
            runner.send()
        self.assertEqual(caught.exception.args[0], 'console_unavailable')
        self.assertEqual(len(user.events), typed)

    def test_finds_window_whose_title_carries_the_renderer_suffix(self):
        user = FakeUser(renderer=' (DirectX 11)', exact=False)
        runner = self.make(user)
        self.assertEqual(runner.send(), 42)
        self.assertEqual(user.texts(), 'run dc_reply.txt')

    def test_ambiguous_titled_windows_are_refused_without_typing(self):
        user = FakeUser(renderer=' (DirectX 11)', exact=False, extra=((77, 42),), foreground=7)
        with self.assertRaises(Rejected) as caught:
            self.make(user).send()
        self.assertEqual(caught.exception.args[0], 'console_unavailable')
        self.assertEqual(user.events, [])

    def test_bound_pid_keeps_scanning_on_the_same_game(self):
        user = FakeUser(renderer=' (DirectX 11)', exact=False, extra=((77, 43),))
        runner = self.make(user)
        runner.send()
        user.foreground = 77
        with self.assertRaises(Rejected) as caught:
            runner.send()
        self.assertEqual(caught.exception.args[0], 'not_foreground')

    def test_pid_is_bound_to_the_window_it_typed_into(self):
        user = FakeUser(owner=42)
        runner = self.make(user)
        runner.send()
        self.assertEqual(runner.pid, 42)
        user.owner = 43
        with self.assertRaises(Rejected) as caught:
            runner.send()
        self.assertEqual(caught.exception.args[0], 'console_unavailable')


if __name__ == '__main__':
    unittest.main()
