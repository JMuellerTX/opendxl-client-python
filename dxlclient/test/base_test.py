""" Base class and functions for the various client tests. """

from __future__ import absolute_import
from functools import wraps
import os
import socket
import sys
from unittest import TestCase
from dxlclient import DxlClientConfig, DxlClient

# pylint: disable=missing-docstring, no-self-use

TEST_CONFIG_ENV = "DXL_TEST_CONFIG"
"""
Environment variable naming the client configuration file the broker-based
tests use. Without it the tests read ``client_config.cfg`` next to this
module. Point it at a configuration provisioned against another broker (for
example one of the TLS profiles in the broker fork's docker-compose.test.yml)
to run the same suite against that broker.
"""


def client_config_path():
    """
    Not named ``test_*``: pytest collects anything that is, and then warns
    that the "test" returned a value instead of asserting.

    :return: path of the client configuration file for the broker-based tests
    :rtype: str
    """
    from_env = os.environ.get(TEST_CONFIG_ENV)
    if from_env:
        return os.path.abspath(from_env)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "client_config.cfg")


def skip_unless_broker_reachable(testcase):
    """
    Skips the calling test when no broker of the test configuration accepts a
    TCP connection (these tests need a live broker, e.g. the Docker image or
    one of the compose profiles; see ``TEST_CONFIG_ENV``).

    :param testcase: the running :class:`unittest.TestCase`
    """
    config = DxlClientConfig.create_dxl_config_from_file(client_config_path())
    for broker in config.brokers:
        for host in (broker.host_name, broker.ip_address):
            if not host:
                continue
            try:
                socket.create_connection((host, broker.port), timeout=1.0).close()
                return
            except (socket.error, OSError):
                pass
    testcase.skipTest("No DXL broker reachable via {}".format(
        client_config_path()))


def atomize(lock):
    def decorator(wrapped):
        @wraps(wrapped)
        def _wrapper(*args, **kwargs):
            with lock:
                return wrapped(*args, **kwargs)
        return _wrapper
    return decorator


class TestDxlClient(DxlClient):
    def _destroy(self, wait_complete=True):
        client = self._client
        super(TestDxlClient, self)._destroy(wait_complete)
        if client:
            # Close out sockets that the MQTT client is holding in order to
            # avoid socket ResourceWarning messages appearing when tests are
            # run on Python 3. This should be removed when this issue is
            # addressed:
            # https://github.com/eclipse/paho.mqtt.python/issues/170
            if hasattr(client, "_sockpairR") and client._sockpairR:
                client._sockpairR.close()
                client._sockpairR = None
            if hasattr(client, "_sockpairW") and client._sockpairW:
                client._sockpairW.close()
                client._sockpairW = None


class BaseClientTest(TestCase):
    DEFAULT_TIMEOUT = 5 * 60
    DEFAULT_RETRIES = 3
    POST_OP_DELAY = 8
    REG_DELAY = 60

    def create_client(self, max_retries=DEFAULT_RETRIES, incoming_message_thread_pool_size=1):
        config = DxlClientConfig.create_dxl_config_from_file(client_config_path())
        config.incoming_message_thread_pool_size = incoming_message_thread_pool_size

        config.connect_retries = max_retries

        return TestDxlClient(config)

if sys.version_info[0] > 2:
    import builtins # pylint: disable=import-error, unused-import
else:
    import __builtin__ # pylint: disable=import-error
    builtins = __builtin__ # pylint: disable=invalid-name
