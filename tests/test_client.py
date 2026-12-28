import unittest
from unittest import mock

from tests.harness import Client, Player, Server, advance, clock, mediaFile, reset, syncplay
from syncplay import constants


class RoomTestCase(unittest.TestCase):
    def setUp(self):
        self.addCleanup(reset)
        self.server = Server()

    def join(self, *names, **options):
        clients = [Client(name, self.server, **options) for name in names]
        advance(3)
        return clients if len(clients) > 1 else clients[0]

    def startPlaying(self, *clients, at=100.0):
        clients[0].player.userSeek(at)
        advance(2)
        for c in clients:
            c.client.changeReadyState(True)
        advance(1)
        clients[0].player.userSetPaused(False)
        advance(3)
        for c in clients:
            self.assertFalse(c.player.paused)


class ClosedPlayerTest(RoomTestCase):
    def close(self, c):
        c.client.playerStopped(c.player)
        c.client.playerStopped(c.player)  # Some players tell it more than once
        c.sent.clear()
        advance(2)

    def test_room_goes_on_and_launching_goes_to_it(self):
        a, b = self.join("a", "b")
        for c in (a, b):
            c.client.loadLocalFile(mediaFile("one.mkv"))
        advance(3)
        self.startPlaying(a, b)
        a.sent.clear()
        self.close(a)
        self.assertTrue(a.client.playerIsClosed and a.client.isLoggedIn())
        self.assertFalse(a.ui.dropped or a.user.isReady() or b.player.paused)
        advance(5)
        self.assertIsNone(b.client.getOffsetOfUser("a"))
        a.client.launchPlayer()
        advance(6)
        self.assertEqual("one.mkv", a.user.file["name"])
        self.assertFalse(a.player.paused or b.player.paused)
        self.assertAlmostEqual(b.player.now(), a.player.now(), delta=1)
        self.assertGreater(b.player.now(), 105)
        self.assertEqual([], a.roomChanges())
        a.player.userSetPaused(True)  # Back in control
        advance(2)
        self.assertTrue(b.player.paused)

    def test_alone_keeps_the_place(self):
        a = self.join("a")
        a.client.loadLocalFile(mediaFile("one.mkv"))
        advance(3)
        self.startPlaying(a)
        a.client.playerStopped(a.player)
        advance(60)
        a.client.launchPlayer()
        advance(6)
        self.assertTrue(a.player.paused)
        self.assertAlmostEqual(103, a.player.now(), delta=1.5)

    def test_playlist_goes_on_without_a_player(self):
        a, b = self.join("a", "b")
        names = "one.mkv", "two.mkv"
        for c in (a, b):
            c.client.fileSwitch.findFilepath = lambda name, highPriority=False: mediaFile(name)
        b.client.playlist.changePlaylist(list(names))
        advance(3)
        for closedAt, index in ((0, 1), (1, None)):
            self.assertEqual(names[closedAt], a.user.file["name"])
            self.close(a)
            if index is not None:
                b.client.changeToPlaylistIndex(index)
                advance(3)
            position = b.player.now()
            a.client.launchPlayer()
            advance(6)
            self.assertEqual(names[1], a.user.file["name"])
            self.assertEqual([], a.roomChanges())
            self.assertEqual(names[1], b.user.file["name"])
            self.assertEqual(position, b.player.now())
            b.player.userSeek(300)
            advance(3)
            self.assertAlmostEqual(300, a.player.now(), delta=1)

    def test_opening_a_file_launches_the_player(self):
        a, b = self.join("a", "b")
        for c in (a, b):
            c.client.loadLocalFile(mediaFile("one.mkv"))
        advance(3)
        self.startPlaying(a, b)
        self.close(a)
        self.assertTrue(a.client.loadLocalFile(mediaFile("two.mkv")))
        advance(6)
        self.assertEqual("two.mkv", a.user.file["name"])
        self.assertTrue(a.player.paused and a.client.isHoldingLocalFile())
        self.close(a)
        a.client.openFile(mediaFile("one.mkv"), fromUser=True)
        advance(6)
        self.assertEqual("one.mkv", a.user.file["name"])
        self.assertEqual([], a.roomChanges())
        self.assertFalse(b.player.paused)

    def test_player_which_does_not_start(self):
        a = self.join("a")
        a.client.playerStopped(a.player)
        with mock.patch.object(Player, "run", side_effect=OSError("missing")):
            a.client.launchPlayer()
            advance(1)
            self.assertTrue(a.client.playerIsClosed)
        with mock.patch.object(Player, "run"):
            a.client.launchPlayer()
            advance(1)
            self.assertFalse(a.client.playerIsClosed)
            advance(constants.PLAYER_LAUNCH_TIMEOUT)
            self.assertTrue(a.client.playerIsClosed)
        a.client.launchPlayer()
        advance(constants.PLAYER_LAUNCH_TIMEOUT + 5)
        self.assertFalse(a.client.playerIsClosed or a.client.playerIsNotReady())

    def test_other_interfaces_still_close(self):
        a = self.join("a", roomUI=False)
        a.client.playerStopped(a.player)
        self.assertTrue(a.ui.dropped)


class SyncToUserTest(RoomTestCase):
    def test_position_and_play(self):
        a, b = self.join("a", "b", rewindOnDesync=False, slowOnDesync=False, fastforwardOnDesync=False)
        for c in (a, b):
            c.client.loadLocalFile(mediaFile("one.mkv"))
        advance(3)
        a.client.syncToUser("nobody")
        self.assertTrue(a.ui.errors)
        self.startPlaying(a, b)
        b.player._set(b.player.now() + 8.0, False)
        b.client._playerPosition += 8.0  # Got ahead gradually, i.e. did not seek
        advance(3)
        self.assertAlmostEqual(8, a.client.getOffsetOfUser("b"), delta=0.3)
        a.client.syncToUser("b")
        advance(2)
        self.assertGreater(a.player.now(), 113)
        self.assertAlmostEqual(a.player.now(), b.player.now(), delta=0.5)
        a.player.userSetPaused(True)
        advance(2)
        for c in (a, b):
            c.client.changeReadyState(True)
        advance(1)
        self.assertTrue(a.player.paused and b.player.paused)
        a.client.syncToUser("b", play=True)
        advance(2)
        self.assertFalse(a.player.paused or b.player.paused)
        self.assertAlmostEqual(a.player.now(), b.player.now(), delta=0.5)


class LocalLoadTest(RoomTestCase):
    def test_starting_with_a_file_follows_the_room(self):
        a = self.join("a")
        for sharedPlaylist in (True, False):
            b = Client("b", self.server, file=mediaFile("one.mkv"), sharedPlaylistEnabled=sharedPlaylist)
            advance(0.3)
            b.player.seekTime = 0.4
            advance(6)
            self.assertEqual("one.mkv", b.user.file["name"])
            self.assertEqual([], [message for message in b.roomChanges() if "State" in str(message)])
            self.assertTrue(b.player.paused)
            self.assertFalse(b.client._isDetachedFromRoom())
            a.client.loadLocalFile(mediaFile("one.mkv"))
            advance(3)
            self.startPlaying(a, b)
            c = Client("c", self.server, file=mediaFile("one.mkv"), sharedPlaylistEnabled=sharedPlaylist)
            advance(8)
            self.assertFalse(c.client.isHoldingLocalFile())
            self.assertFalse(c.player.paused)
            self.assertAlmostEqual(a.player.now(), c.player.now(), delta=1)
            self.assertFalse(a.player.paused)
            self.assertEqual([], [message for message in c.roomChanges() if "State" in str(message)])
            b.client.stop()
            c.client.stop()
            a.player.userSetPaused(True)
            advance(2)

    def test_nobody_starts_the_room_without_a_file(self):
        with mock.patch.object(Player, "askForStatus", lambda player: player.client.updatePlayerStatus(False, 0.0)):
            # What VLC reports before it has a file
            a = self.join("a")
        self.assertTrue(a.client._globalPaused)
        self.assertEqual(0, a.client.getGlobalPosition())
        a.client.loadLocalFile(mediaFile("one.mkv"))
        advance(5)
        self.assertFalse(a.client.isHoldingLocalFile())
        self.assertTrue(a.player.paused)
        self.assertEqual(0, a.player.now())

    def test_paused_load_does_not_affect_a_playing_room(self):
        a, b = self.join("a", "b")
        a.open("one.mkv")
        b.open("one.mkv")
        self.startPlaying(a, b)
        a.client.playlist.changePlaylist(["one.mkv", "two.mkv"])
        advance(6)
        self.assertFalse(b.player.paused)
        a.sent.clear()
        a.player.seekTime = 0.4  # Old positions reported meanwhile must not count as seeks
        before = b.player.now()
        a.client.loadLocalFile(mediaFile("two.mkv"))  # Also in the shared playlist
        advance(10)
        self.assertEqual([], a.roomChanges())
        self.assertEqual("two.mkv", a.user.file["name"])
        self.assertTrue(a.player.paused)
        self.assertFalse(a.user.isReady())
        self.assertFalse(b.player.paused)
        self.assertAlmostEqual(before + 10, b.player.now(), delta=0.5)
        self.assertEqual("one.mkv", b.user.file["name"])
        self.assertEqual("two.mkv", b.client.userlist._users["a"].file["name"])
        # Pressing play joins in again, again without the others noticing
        a.player.userSetPaused(False)
        advance(5)
        self.assertFalse(a.client.isHoldingLocalFile())
        self.assertAlmostEqual(b.player.now(), a.player.now(), delta=1)
        self.assertEqual([], [c for c in a.roomChanges()])
        self.assertAlmostEqual(before + 15, b.player.now(), delta=0.5)
        self.assertTrue(a.user.isReady())
        a.player.seekTime = 0
        # From then on it is an ordinary member of the room
        a.player.userSetPaused(True)
        advance(2)
        self.assertTrue(b.player.paused)

    def test_load_into_a_paused_room_follows_the_room_afterwards(self):
        a, b = self.join("a", "b")
        a.open("one.mkv")
        b.open("one.mkv")
        a.player.userSeek(200)
        advance(2)
        a.sent.clear()
        a.player.seekTime = 0.4
        a.client.loadLocalFile(mediaFile("two.mkv"))
        advance(5)
        a.player.seekTime = 0
        self.assertFalse(a.client.isHoldingLocalFile())
        self.assertEqual([], a.roomChanges())
        self.assertTrue(a.player.paused)
        self.assertAlmostEqual(200, b.player.now(), delta=1)
        self.startPlaying(b, a)

    def test_independent_file_is_not_replaced_by_playlist_file(self):
        a = self.join("a")
        a.open("one.mkv")
        a.client.playlist.changePlaylist(["one.mkv"])
        advance(6)
        a.client.loadLocalFile(mediaFile("three.mkv"))
        advance(3)
        a.client.fileSwitchFoundFiles()
        advance(3)
        self.assertEqual("three.mkv", a.user.file["name"])

    def test_player_which_does_not_open_the_file(self):
        a = self.join("a")
        a.player.brokenFiles = True
        a.client.loadLocalFile(mediaFile("broken.mkv"))
        advance(constants.LOCAL_LOAD_TIMEOUT + 1)
        self.assertFalse(a.client.isHoldingLocalFile())
        self.assertIn("broken.mkv", a.ui.errors[-1][0])
        self.assertFalse(a.client.loadLocalFile("Z:/missing.mkv"))

    def test_opening_another_file_in_the_player_withdraws_readiness(self):
        a = self.join("a")
        a.open("one.mkv")
        a.client.changeReadyState(True)
        advance(1)
        self.assertTrue(a.user.isReady())
        a.open("two.mkv")
        self.assertFalse(a.user.isReady())


class RecoveryTest(RoomTestCase):
    def test_automatic_rejoin_after_network_loss(self):
        a, b = self.join("a", "b")
        a.open("one.mkv")
        b.open("one.mkv")
        self.startPlaying(a, b)
        a.ui.statuses.clear()
        a.client._protocol.transport.loseConnection()
        advance(0.1)
        self.assertEqual(constants.CONNECTION_WAITING, a.client.connectionStatus)
        advance(4)
        self.assertEqual([constants.CONNECTION_WAITING, constants.CONNECTION_CONNECTED], a.ui.statuses)
        self.assertEqual(a.client.getUsername(), "a")
        self.assertTrue(a.user.isReady())  # The room is still playing
        self.assertAlmostEqual(b.player.now(), a.player.now(), delta=1)
        self.assertFalse(any(critical for _, critical in a.ui.errors))

    def test_restarted_server_gets_the_position_back_paused(self):
        a, b = self.join("a", "b")
        a.open("one.mkv")
        b.open("one.mkv")
        self.startPlaying(a, b, at=600)
        self.server.stop()
        advance(20)
        self.assertFalse(a.player.paused)  # Playback survives the outage
        self.server.start()
        advance(40)
        for c in (a, b):
            self.assertEqual(constants.CONNECTION_CONNECTED, c.client.connectionStatus)
            self.assertTrue(c.player.paused)
            self.assertGreater(c.player.now(), 600)
            self.assertFalse(c.user.isReady())
        self.assertAlmostEqual(a.player.now(), b.player.now(), delta=1)

    def test_managed_room_gets_its_position_back_from_the_operator(self):
        a = self.join("a")
        a.client.createControlledRoom("managed")
        advance(3)
        self.assertTrue(a.user.isController())
        a.open("one.mkv")
        a.player.userSeek(500)
        advance(3)
        salt = self.server.factory._salt
        self.server.stop()
        advance(5)
        self.server.kwargs["salt"] = salt
        self.server.start()
        self.server.factory._salt = salt
        advance(40)
        self.assertTrue(a.user.isController())
        self.assertAlmostEqual(500, a.player.now(), delta=1)
        self.assertAlmostEqual(500, self.server.room(a.client.getRoom()).getPosition(), delta=1)

    def test_paused_during_outage_does_not_rewind_the_others(self):
        a, b = self.join("a", "b", pauseOnDisconnect=True)
        a.open("one.mkv")
        b.open("one.mkv")
        self.startPlaying(a, b)
        advance(5)
        start, startedAt = b.player.now(), clock.seconds()
        a.player.seekTime = 0.4
        link = a.client._protocol.transport.peer
        endpoint = syncplay.client.HostnameEndpoint.connect
        try:  # Only a loses its connection
            from twisted.internet import defer, error
            syncplay.client.HostnameEndpoint.connect = lambda *args: defer.fail(error.ConnectError())
            link.loseConnection()
            advance(15)
            self.assertTrue(a.player.paused)
            self.assertFalse(b.player.paused)
        finally:
            syncplay.client.HostnameEndpoint.connect = endpoint
        advance(40)
        self.assertEqual(constants.CONNECTION_CONNECTED, a.client.connectionStatus)
        self.assertAlmostEqual(start + clock.seconds() - startedAt, b.player.now(), delta=1)
        self.assertAlmostEqual(b.player.now(), a.player.now(), delta=1)
        self.assertFalse(a.player.paused)

    def test_independent_file_survives_a_server_restart(self):
        a = self.join("a")
        a.open("one.mkv")
        a.client.playlist.changePlaylist(["zero.mkv", "one.mkv"])
        advance(6)
        a.client.loadLocalFile(mediaFile("three.mkv"))
        advance(5)
        self.server.stop()
        advance(3)
        self.server.start()
        advance(30)
        self.assertEqual("three.mkv", a.user.file["name"])
        self.assertEqual(["zero.mkv", "one.mkv"], self.server.room().getPlaylist())

    def test_no_autoplay_from_old_readiness(self):
        a, b = self.join("a", "b")
        for c in (a, b):
            c.open("one.mkv")
            c.client.changeReadyState(True)
        advance(1)
        self.server.stop()
        advance(1)
        for c in (a, b):  # Everybody still looks ready, but nobody can tell
            c.client.autoPlayThreshold = 2
            c.client.changeAutoplayState(True)
        advance(10)
        self.server.start()
        advance(40)
        for c in (a, b):
            self.assertTrue(c.player.paused)
            self.assertFalse(c.user.isReady())
        for c in (a, b):
            c.client.changeReadyState(True)
        advance(6)
        self.assertFalse(a.player.paused)
        self.assertFalse(b.player.paused)

    def test_repeated_manual_retries_make_one_connection(self):
        a = self.join("a")
        self.server.stop()
        advance(60)
        self.assertEqual(constants.CONNECTION_WAITING, a.client.connectionStatus)
        self.assertFalse(a.ui.dropped)
        self.server.start()
        attempts = self.server.connectionAttempts
        for _ in range(10):
            a.client.manualReconnect()
        advance(0.1)
        for _ in range(10):  # Attempts are only repeated if they take too long
            a.client.manualReconnect() if a.client.connectionStatus != constants.CONNECTION_CONNECTED else None
        advance(3)
        self.assertEqual(attempts + 1, self.server.connectionAttempts)
        self.assertEqual(constants.CONNECTION_CONNECTED, a.client.connectionStatus)
        self.assertEqual(1, len(self.server.room().getWatchers()))

    def test_manual_reconnect_while_connected_is_not_repeated(self):
        a = self.join("a")
        attempts = self.server.connectionAttempts
        for _ in range(5):
            a.client.manualReconnect()
        advance(3)
        self.assertEqual(attempts + 1, self.server.connectionAttempts)
        self.assertEqual(1, len(self.server.room().getWatchers()))

    def test_retry_time_is_accurate_and_bounded(self):
        a = self.join("a")
        self.server.stop()
        advance(120)
        attempts = self.server.connectionAttempts
        remaining = a.client.connectionAttemptTime - syncplay.client.time.time()
        self.assertTrue(0 < remaining <= constants.ROOM_UI_MAX_RETRY_DELAY)
        advance(remaining - 0.2)
        self.assertEqual(attempts, self.server.connectionAttempts)
        advance(0.3)
        self.assertEqual(attempts + 1, self.server.connectionAttempts)

    def test_wrong_password_is_not_retried(self):
        a = self.join("a")
        self.server.stop()
        self.server.kwargs["password"] = "secret"
        self.server.start()
        advance(10)
        self.assertEqual(constants.CONNECTION_FAILED, a.client.connectionStatus)
        self.assertIn("assword", a.client.connectionError)
        attempts = self.server.connectionAttempts
        advance(120)
        self.assertEqual(attempts, self.server.connectionAttempts)
        self.assertFalse(a.ui.dropped)
        self.server.kwargs["password"] = ""
        self.server.start()
        a.client.manualReconnect()
        advance(3)
        self.assertEqual(constants.CONNECTION_CONNECTED, a.client.connectionStatus)

    def test_actions_while_disconnected_are_harmless(self):
        for roomUI in (True, False):
            a = self.join("a", roomUI=roomUI)
            a.open("one.mkv")
            self.server.stop()
            advance(1)
            a.client.toggleReady()
            a.client.setPlaylistIndex(0)
            a.client.setOthersReadiness("b", True)
            a.client.setUserOffset(-5)
            a.client.createControlledRoom("x")
            a.client.sendChat("hello")
            a.player.userSetPaused(False)
            advance(1)
            a.player.userSetPaused(True)
            advance(1)
            self.assertTrue(a.client._askPlayerTimer.running)
            self.server.start()
            advance(30)
            self.assertTrue(a.client.isLoggedIn())

    def test_leaving_a_room_during_an_outage(self):
        a, b = self.join("a", "b")
        self.server.stop()
        advance(1)
        a.client.setRoom("elsewhere")
        self.server.start()
        advance(30)
        self.assertEqual("elsewhere", a.client.getRoom())
        self.assertIn("elsewhere", self.server.factory._roomManager._rooms)

    def test_first_connection_failure_still_ends_startup(self):
        self.server.stop()
        a = Client("a", self.server)
        advance(1)
        self.assertTrue(any(critical for _, critical in a.ui.errors))
        self.assertTrue(a.ui.dropped)


class ReadinessTest(RoomTestCase):
    def ready(self):
        a, b = self.join("a", "b")
        for c in (a, b):
            c.open("one.mkv")
        a.client.autoPlayThreshold = 2
        a.client.changeAutoplayState(True)
        for c in (a, b):
            c.client.changeReadyState(True)
        advance(1.5)
        return a, b

    def test_countdown_starts_once(self):
        a, b = self.ready()
        self.assertEqual([3, 2], a.ui.countdown)
        a.client.autoplayCheck()
        a.client.autoplayCheck()
        advance(4)
        self.assertEqual([3, 2, 1, 0, None], a.ui.countdown)
        self.assertFalse(a.player.paused)
        self.assertFalse(b.player.paused)

    def test_manual_cancel(self):
        a, b = self.ready()
        a.client.cancelAutoplayCountdown()
        advance(10)
        self.assertEqual([3, 2, None], a.ui.countdown)
        self.assertFalse(a.user.isReady())
        self.assertTrue(a.player.paused)

    def test_cancelled_when_somebody_is_no_longer_ready(self):
        a, b = self.ready()
        b.client.changeReadyState(False)
        advance(10)
        self.assertIsNone(a.ui.countdown[-1])
        self.assertTrue(a.player.paused)

    def test_cancelled_by_disconnect(self):
        a, b = self.ready()
        self.server.stop()
        advance(10)
        self.assertIsNone(a.ui.countdown[-1])
        self.assertTrue(a.player.paused)


class ChatTest(RoomTestCase):
    def test_delivered_once_to_everybody(self):
        a, b = self.join("a", "b")
        c = self.join("c", room="other")
        a.client.sendChat("<b>hi</b>")
        advance(1)
        self.assertEqual([("a", "<b>hi</b>")], a.ui.chat)
        self.assertEqual([("a", "<b>hi</b>")], b.ui.chat)
        self.assertEqual([], c.ui.chat)

    def test_player_is_not_used_if_the_overlay_shows_chat(self):
        a = self.join("a", overlay=True)
        b = self.join("b")
        a.player.osd.clear()
        b.player.osd.clear()
        b.client.sendChat("hello")
        advance(1)
        self.assertEqual([], a.player.osd)
        self.assertEqual(1, len([m for m in b.player.osd if "hello" in m]))

    def test_console_and_other_platforms_get_chat_as_before(self):
        a = self.join("a", roomUI=False)
        a.client.sendChat("hello")
        advance(1)
        self.assertEqual(1, a.ui.messages.count("<a> hello"))

    def test_wording_for_somebody_leaving(self):
        a, b = self.join("a", "b")
        b.client.stop()
        advance(1)
        self.assertIn((constants.NOTICE_LEAVE, "b left or lost connection"), a.ui.notices)


class PositionTest(RoomTestCase):
    def test_offsets_between_users(self):
        a, b = self.join("a", "b", rewindOnDesync=False, slowOnDesync=False, fastforwardOnDesync=False)
        a.open("one.mkv")
        b.open("one.mkv")
        self.startPlaying(a, b)
        advance(3)
        self.assertAlmostEqual(0, a.client.getOffsetOfUser("b"), delta=0.3)
        b.client._player._set(b.player.now() - 3.0, False)
        b.client._playerPosition -= 3.0  # Fell behind gradually, i.e. did not seek
        advance(3)
        self.assertAlmostEqual(-3, a.client.getOffsetOfUser("b"), delta=0.3)
        self.assertAlmostEqual(3, b.client.getOffsetOfUser("a"), delta=0.3)

    def test_everybody_paused_apart(self):
        a, b = self.join("a", "b", rewindOnDesync=False)
        a.open("one.mkv")
        self.assertIsNone(a.client.getOffsetOfUser("b"))  # No file
        b.open("one.mkv")
        a.player.userSeek(100)
        advance(3)
        self.assertAlmostEqual(0, a.client.getOffsetOfUser("b"), delta=0.2)

    def test_unavailable_when_stale_or_private(self):
        a = self.join("a")
        b = self.join("b", sharePlaybackPosition=False)
        for c in (a, b):
            c.open("one.mkv")
        advance(2)
        self.assertIsNone(a.client.getOffsetOfUser("b"))
        self.assertIsNotNone(b.client.getOffsetOfUser("a"))
        a.client._askPlayerTimer.stop()  # The player of a hangs
        advance(12)
        self.assertIsNone(b.client.getOffsetOfUser("a"))

    def test_only_the_same_room(self):
        a, b = self.join("a", "b")
        c = self.join("c", room="other")
        for x in (a, b, c):
            x.open("one.mkv")
        advance(2)
        self.assertEqual({"b"}, set(a.client.userPositions._samples))
        self.assertEqual({}, c.client.userPositions._samples)

    def test_reports_the_real_position_when_others_should_not_slow_down(self):
        a, b = self.join("a", "b", dontSlowDownWithMe=True, rewindOnDesync=False, fastforwardOnDesync=False)
        for x in (a, b):
            x.open("one.mkv")
        self.startPlaying(a, b)
        b.player._set(b.player.now() - 3.0, False)
        b.client._playerPosition -= 3.0
        advance(3)
        self.assertAlmostEqual(-3, a.client.getOffsetOfUser("b"), delta=0.4)


class OldPeerTest(RoomTestCase):
    def test_new_client_on_old_server(self):
        getFeatures = syncplay.server.SyncFactory.getFeatures
        wantsUserPositions = syncplay.server.Watcher.wantsUserPositions
        try:
            syncplay.server.SyncFactory.getFeatures = lambda self: {
                k: v for k, v in getFeatures(self).items() if k != "userPositions"}
            syncplay.server.Watcher.wantsUserPositions = lambda self: False
            a, b = self.join("a", "b")
            for x in (a, b):
                x.open("one.mkv")
            self.startPlaying(a, b)
            self.assertFalse([m for m in a.sent if "userPosition" in m.get("State", {})])
            # Worked out from what such a server sends anyway
            self.assertAlmostEqual(0, a.client.getOffsetOfUser("b"), delta=0.5)
            for c in (a, b):
                c.client._config.update(rewindOnDesync=False, slowOnDesync=False)
            b.player._set(b.player.now() - 3.0, False)
            b.client._playerPosition -= 3.0
            advance(8)
            self.assertAlmostEqual(-3, a.client.getOffsetOfUser("b"), delta=0.5)
            self.assertAlmostEqual(3, b.client.getOffsetOfUser("a"), delta=0.5)
            a.client.syncToUser("b")
            advance(3)
            self.assertAlmostEqual(0, a.player.now() - b.player.now(), delta=0.5)
            self.assertAlmostEqual(0, b.client.getOffsetOfUser("a"), delta=0.5)
            b.player.userSeek(1000)
            advance(3)
            a.player.userSetPaused(True)
            advance(3)
            self.assertAlmostEqual(1003, a.player.now(), delta=1)
            for x, other in ((a, "b"), (b, "a")):
                self.assertAlmostEqual(0, x.client.getOffsetOfUser(other), delta=0.5)
        finally:
            syncplay.server.SyncFactory.getFeatures = getFeatures
            syncplay.server.Watcher.wantsUserPositions = wantsUserPositions

    def test_old_client_on_new_server(self):
        getFeatures = syncplay.client.SyncplayClient.getFeatures
        old = Client("old", self.server, roomUI=False)
        old.client.getFeatures = lambda: {
            k: v for k, v in getFeatures(old.client).items() if k != "userPositions"}
        old.client.getSharedPositionSample = lambda: None
        received = []
        old.client.manualReconnect()
        advance(3)
        old.client.userPositions.update = lambda *args: received.append(args)
        new = self.join("new")
        for x in (old, new):
            x.open("one.mkv")
        self.startPlaying(new, old)
        self.assertEqual([], received)
        self.assertIsNone(new.client.getOffsetOfUser("old"))

    def test_malformed_samples_are_ignored(self):
        a, b = self.join("a", "b")
        for x in (a, b):
            x.open("one.mkv")
        watcher = self.server.room()._watchers["a"]
        good = {"position": 5, "paused": True}
        for bad in (None, 5, [], {}, {"position": "5", "paused": True}, {"position": -1, "paused": True},
                    {"position": float("nan"), "paused": True}, {"position": float("inf"), "paused": True},
                    {"position": 10 ** 12, "paused": True}, {"position": True, "paused": True},
                    {"position": 5, "paused": 1}):
            watcher.setReportedPosition(good, 0)
            self.assertIsNotNone(watcher.getReportedPosition())
            watcher.setReportedPosition(bad, 0)
            self.assertIsNone(watcher.getReportedPosition(), bad)
        a.client.userPositions.update({"b": {"position": "x"}, "c": dict(good, age=-1), "d": dict(good, age=1), 5: None})
        self.assertEqual({"d"}, set(a.client.userPositions._samples))
        a.client.userPositions.update("nonsense")
        self.assertEqual({}, a.client.userPositions._samples)


if __name__ == "__main__":
    unittest.main()
