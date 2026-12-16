"""The suite's own guard: nothing in a test can reach the network."""
import socket

import pytest

from intake import fetch


def test_a_socket_cannot_connect():
    with pytest.raises(BaseException) as caught:
        socket.create_connection(("127.0.0.1", 9), timeout=0.2)
    assert type(caught.value).__name__ == "WentOnline"


def test_the_readers_transport_cannot_go_online():
    with pytest.raises(BaseException) as caught:
        fetch.urllib_transport("http://127.0.0.1:9/", {"User-Agent": fetch.UA})
    assert type(caught.value).__name__ == "WentOnline"


def test_the_calendar_readers_calls_cannot_go_online():
    from intake import read_calendar as rc
    with pytest.raises(BaseException) as caught:
        rc.remaining_credits("fc-not-a-real-key")
    assert type(caught.value).__name__ == "WentOnline"
