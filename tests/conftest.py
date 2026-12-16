"""No test goes online: a test that opens a connection fails, even where the code under test catches errors."""
import socket

import pytest


class WentOnline(BaseException):
    """Raised in place of a connection. Not an Exception, so 'except Exception' in a transport cannot hide it."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise WentOnline("a test tried to open a connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
