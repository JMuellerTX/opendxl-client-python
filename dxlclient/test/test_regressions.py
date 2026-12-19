# -*- coding: utf-8 -*-
################################################################################
# Copyright (c) 2018 McAfee LLC - All Rights Reserved.
################################################################################

"""
Regression tests for bugs fixed in the client (msgpack >= 1.0 wire
compatibility, large payloads, request manager bookkeeping, file truncation,
configuration defaults, service re-registration retries and connection
failure handling).
"""

# Run with python -m unittest dxlclient.test.test_regressions

from __future__ import absolute_import
import os
import shutil
import tempfile
import threading
import time
import unittest

from nose.plugins.attrib import attr
from mock import MagicMock, patch

from dxlclient import Broker, DxlClient, DxlClientConfig, DxlException, \
    DxlUtils, ErrorResponse, Event, Message, Request, RequestManager, \
    Response, UuidGenerator, WaitTimeoutException
from dxlclient.callbacks import RequestCallback, ResponseCallback
from dxlclient.service import _ServiceRegistrationHandler, \
    ServiceRegistrationInfo
from dxlclient.test.base_test import BaseClientTest, client_config_path, skip_unless_broker_reachable

# pylint: disable=missing-docstring, protected-access


class MessageWireFormatTest(unittest.TestCase):
    """
    The DXL wire format is the legacy msgpack format (no "bin" family, no
    "str"/"bin" distinction). msgpack >= 1.0 changed the packer and unpacker
    defaults; these tests fail if the legacy format is not pinned explicitly.
    """

    def test_event_round_trip_with_str_fields(self):
        event = Event(destination_topic="/test/topic")
        event.payload = b"hello-payload"
        event.broker_ids = ["{broker-1}", "{broker-2}"]
        event.other_fields = {"key": "value"}

        result = Message._from_bytes(event._to_bytes())

        self.assertIsInstance(result.message_id, str)
        self.assertEqual(event.message_id, result.message_id)
        self.assertEqual(b"hello-payload", result.payload)
        self.assertEqual(["{broker-1}", "{broker-2}"], result.broker_ids)
        self.assertTrue(all(isinstance(b, str) for b in result.broker_ids))
        self.assertEqual({"key": "value"}, result.other_fields)
        self.assertIsInstance(list(result.other_fields.keys())[0], str)

    def test_odd_other_fields_array_keeps_pairs_and_warns(self):
        """
        ``otherFields`` travels as a flat [key, value, key, value, ...]
        array. A foreign client can send an odd number of entries; the
        trailing key used to be dropped silently. The complete pairs must
        survive and the drop must be visible in the log (G-3 in gemini.md).
        """
        import io
        import logging
        import msgpack
        packer = msgpack.Packer(use_bin_type=False)
        buf = io.BytesIO()
        for obj in (1, Message.MESSAGE_TYPE_EVENT, "{id}", "{src}", "{brk}",
                    [], [], b"payload", ["k1", "v1", "k2"]):
            buf.write(packer.pack(obj))

        records = []
        handler = logging.Handler()
        handler.emit = records.append
        message_logger = logging.getLogger("dxlclient.message")
        message_logger.addHandler(handler)
        try:
            result = Message._from_bytes(buf.getvalue())
        finally:
            message_logger.removeHandler(handler)

        self.assertEqual({"k1": "v1"}, result.other_fields)
        self.assertEqual(b"payload", result.payload)
        self.assertEqual(1, len(records))
        self.assertEqual(logging.WARNING, records[0].levelno)
        self.assertIn("k2", records[0].getMessage())

    def test_request_round_trip_preserves_service_id_as_str(self):
        request = Request(destination_topic="/test/service")
        request.service_id = "{service-id}"
        request.reply_to_topic = "/reply/topic"
        request.payload = b"ping"

        result = Message._from_bytes(request._to_bytes())

        self.assertIsInstance(result, Request)
        self.assertEqual("{service-id}", result.service_id)
        self.assertEqual("/reply/topic", result.reply_to_topic)
        self.assertEqual(b"ping", result.payload)

    def test_error_response_round_trip(self):
        request = Request(destination_topic="/test/service")
        request.reply_to_topic = "/reply/topic"
        error = ErrorResponse(request, error_code=42, error_message="boom")

        result = Message._from_bytes(error._to_bytes())

        self.assertIsInstance(result, ErrorResponse)
        self.assertEqual(42, result.error_code)
        self.assertEqual("boom", result.error_message)
        self.assertEqual(request.message_id, result.request_message_id)

    def test_payload_uses_legacy_raw_family_on_the_wire(self):
        # A 3 byte payload is encoded as "fixraw" (0xa3) in the legacy format.
        # With msgpack >= 1.0 defaults (use_bin_type=True) it would be encoded
        # as "bin 8" (0xc4 0x03), which brokers / other clients do not expect.
        event = Event(destination_topic="/test/topic")
        event.payload = b"abc"

        raw = event._to_bytes()

        self.assertIn(b"\xa3abc", raw)
        self.assertNotIn(b"\xc4\x03abc", raw)

    def test_payload_larger_than_one_mebibyte(self):
        # Older msgpack versions limit str/bin values to 1 MiB by default
        # (max_str_len / max_bin_len), which broke receiving responses
        # larger than 1 MiB from brokers with a raised messageSizeLimit.
        payload = b"x" * (2 * 1024 * 1024 + 1)
        event = Event(destination_topic="/test/topic")
        event.payload = payload

        result = Message._from_bytes(event._to_bytes())

        self.assertEqual(len(payload), len(result.payload))
        self.assertEqual(payload, result.payload)

    def test_unknown_message_type_raises_dxl_exception(self):
        import msgpack
        packer = msgpack.Packer(use_bin_type=False)
        raw = packer.pack(Message.MESSAGE_VERSION) + packer.pack(99)

        with self.assertRaises(DxlException) as context:
            Message._from_bytes(raw)
        self.assertIn("99", str(context.exception))

    def test_v3_message_round_trip_preserves_source_client_instance_id(self):
        import io
        import msgpack
        packer = msgpack.Packer(use_bin_type=False)
        buf = io.BytesIO()
        for obj in (3, Message.MESSAGE_TYPE_EVENT, "{id}", "{src}", "{brk}",
                    [], [], b"payload", ["k1", "v1"], "{tenant}", ["{dest}"],
                    "{instance-123}"):
            buf.write(packer.pack(obj))

        unpacked = Message._from_bytes(buf.getvalue())
        self.assertEqual(3, unpacked.version)
        self.assertEqual("{instance-123}", unpacked.source_client_instance_id)

        reencoded = Message._from_bytes(unpacked._to_bytes())
        self.assertEqual(3, reencoded.version)
        self.assertEqual("{instance-123}", reencoded.source_client_instance_id)
        self.assertEqual({"k1": "v1"}, reencoded.other_fields)


class MockDxlClient(object):
    def __init__(self, fail_send=False):
        self.unique_id = UuidGenerator.generate_id_as_string()
        self.fail_send = fail_send
        self.sent_requests = []

    def add_response_callback(self, channel, response_callback):
        pass

    def _send_request(self, request):
        if self.fail_send:
            raise DxlException("send failed")
        self.sent_requests.append(request)


class MockResponseCallback(ResponseCallback):
    def __init__(self):
        super(MockResponseCallback, self).__init__()
        self.responses = []

    def on_response(self, response):
        self.responses.append(response)


class MockRequestCallback(RequestCallback):
    def on_request(self, request):
        pass


class RequestManagerRegressionTest(unittest.TestCase):

    def test_async_callback_is_removed_when_send_fails(self):
        client = MockDxlClient(fail_send=True)
        request_manager = RequestManager(client)
        request = Request(destination_topic="/test/service")

        with self.assertRaises(DxlException):
            request_manager.async_request(request, MockResponseCallback())

        # The callback used to be looked up by the destination topic instead
        # of the message identifier and therefore leaked.
        self.assertEqual(0, request_manager._get_async_callback_count())
        self.assertEqual(0, request_manager.get_current_request_queue_size())

    def test_sync_request_timeout_is_not_extended_by_other_responses(self):
        client = MockDxlClient()
        request_manager = RequestManager(client)
        request = Request(destination_topic="/test/service")
        other_request = Request(destination_topic="/test/service")

        def deliver_unrelated_responses():
            # Wake up the waiting thread repeatedly with responses for a
            # different request. Previously each wake-up restarted the
            # full timeout.
            for _ in range(5):
                threading.Event().wait(0.05)
                other_request.reply_to_topic = "/reply"
                request_manager.on_response(Response(other_request))

        thread = threading.Thread(target=deliver_unrelated_responses)
        thread.daemon = True
        start = threading.Event()
        thread.start()
        start.set()

        import time
        started = time.time()
        with self.assertRaises(WaitTimeoutException):
            request_manager.sync_request(request, 0.5)
        elapsed = time.time() - started
        thread.join()

        self.assertLess(elapsed, 2.0)

    def test_concurrent_async_callback_registration_and_removal(self):
        client = MockDxlClient()
        request_manager = RequestManager(client)
        errors = []

        def worker(worker_id):
            try:
                for i in range(200):
                    req = Request(destination_topic="/test/service")
                    req._message_id = "msg-{}-{}".format(worker_id, i)
                    request_manager.register_async_callback(req, MockResponseCallback())
                    request_manager.unregister_async_callback(req.message_id)
                    request_manager.unregister_async_callback(req.message_id)
                    request_manager._get_async_callback_count()
            except Exception as ex:  # pylint: disable=broad-except
                errors.append(ex)

        threads = [threading.Thread(target=worker, args=(idx,)) for idx in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)

        self.assertEqual([], errors)
        self.assertEqual(0, request_manager._get_async_callback_count())


class SaveToFileTest(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_existing_file_is_truncated(self):
        filename = os.path.join(self.temp_dir, "sub", "client.key")
        DxlUtils.save_to_file(filename, "A" * 100)
        DxlUtils.save_to_file(filename, "B" * 10)

        with open(filename, "r") as handle:
            content = handle.read()

        # Previously the file was opened without O_TRUNC, leaving 90 "A"
        # characters after the new content.
        self.assertEqual("B" * 10, content)

    def test_bytes_are_written(self):
        filename = os.path.join(self.temp_dir, "data.bin")
        DxlUtils.save_to_file(filename, b"\x00\x01\x02")
        DxlUtils.save_to_file(filename, b"\x03")

        with open(filename, "rb") as handle:
            self.assertEqual(b"\x03", handle.read())


class ClientConfigRegressionTest(unittest.TestCase):

    def test_write_config_with_default_websocket_brokers_round_trips(self):
        temp_dir = tempfile.mkdtemp()
        try:
            config_file = os.path.join(temp_dir, "dxlclient.config")
            config = DxlClientConfig(
                broker_ca_bundle="ca.crt",
                cert_file="client.crt",
                private_key="client.key",
                brokers=[Broker(host_name="broker.local", unique_id="b1",
                                ip_address="127.0.0.1", port=8883)])
            config.write(config_file)
            reloaded = DxlClientConfig.create_dxl_config_from_file(config_file)
            self.assertEqual(1, len(reloaded.brokers))
            self.assertEqual("b1", reloaded.brokers[0].unique_id)
            self.assertEqual(0, len(reloaded.websocket_brokers))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_websockets_default_when_only_websocket_brokers_given(self):
        config = DxlClientConfig(broker_ca_bundle="ca.crt",
                                 cert_file="client.crt",
                                 private_key="client.key",
                                 brokers=[],
                                 websocket_brokers=[Broker.parse("wss://b1")])

        self.assertTrue(config.use_websockets)
        self.assertEqual(1, len(config.brokers))

    def test_tcp_default_when_tcp_brokers_given(self):
        config = DxlClientConfig(broker_ca_bundle="ca.crt",
                                 cert_file="client.crt",
                                 private_key="client.key",
                                 brokers=[Broker.parse("ssl://b1")],
                                 websocket_brokers=[Broker.parse("wss://b1")])

        self.assertFalse(config.use_websockets)

    def test_tls_ciphers_default_and_override(self):
        config = DxlClientConfig(broker_ca_bundle="ca.crt",
                                 cert_file="client.crt",
                                 private_key="client.key",
                                 brokers=[Broker.parse("ssl://b1")])

        self.assertEqual(DxlClientConfig._DEFAULT_TLS_CIPHERS,
                         config.tls_ciphers)
        config.tls_ciphers = None
        self.assertIsNone(config.tls_ciphers)

    def test_default_cipher_list_contains_strong_and_legacy_suites(self):
        import ssl
        context = ssl.SSLContext(DxlClient._get_tls_protocol())
        context.set_ciphers(DxlClientConfig._DEFAULT_TLS_CIPHERS)
        names = [cipher["name"] for cipher in context.get_ciphers()]

        # master targets DXL >= 6.1.1: forward-secrecy suites only, the
        # legacy RSA key transport suite is not offered by default
        self.assertNotIn("AES128-SHA256", names)
        self.assertTrue(any(name.startswith("ECDHE-") for name in names))
        self.assertTrue(all(name.startswith(("TLS_", "ECDHE-", "DHE-"))
                            for name in names))
        self.assertFalse(any("NULL" in name for name in names))

    def test_tls_ciphers_from_config_file(self):
        temp_dir = tempfile.mkdtemp()
        try:
            config_file = os.path.join(temp_dir, "dxlclient.config")
            for value, expected in (
                    (None, DxlClientConfig._DEFAULT_TLS_CIPHERS),
                    ("default", None),
                    ("", None),
                    ("ECDHE+AESGCM:!aNULL", "ECDHE+AESGCM:!aNULL")):
                general = "" if value is None else \
                    "TlsCiphers = {}\n".format(value)
                with open(config_file, "w") as handle:
                    handle.write(
                        "[General]\n" + general +
                        "[Certs]\nBrokerCertChain = ca.crt\n"
                        "CertFile = client.crt\nPrivateKey = client.key\n"
                        "[Brokers]\nb1 = b1;8883;broker1\n")
                config = DxlClientConfig.create_dxl_config_from_file(
                    config_file)
                self.assertEqual(expected, config.tls_ciphers,
                                 "TlsCiphers={!r}".format(value))

            # Round trip through write(): the value is persisted
            config.tls_ciphers = "AES128-SHA256"
            config.write(config_file)
            config = DxlClientConfig.create_dxl_config_from_file(config_file)
            self.assertEqual("AES128-SHA256", config.tls_ciphers)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_tls_min_version_default_validation_and_config_file(self):
        config = DxlClientConfig(broker_ca_bundle="ca.crt",
                                 cert_file="client.crt",
                                 private_key="client.key",
                                 brokers=[Broker.parse("ssl://b1")])
        self.assertEqual("1.2", config.tls_min_version)
        config.tls_min_version = "1.3"
        self.assertEqual("1.3", config.tls_min_version)
        with self.assertRaises(ValueError):
            config.tls_min_version = "1.0"

        temp_dir = tempfile.mkdtemp()
        try:
            config_file = os.path.join(temp_dir, "dxlclient.config")
            with open(config_file, "w") as handle:
                handle.write(
                    "[General]\nTlsMinVersion = 1.3\n"
                    "[Certs]\nBrokerCertChain = ca.crt\n"
                    "CertFile = client.crt\nPrivateKey = client.key\n"
                    "[Brokers]\nb1 = b1;8883;broker1\n")
            config = DxlClientConfig.create_dxl_config_from_file(config_file)
            self.assertEqual("1.3", config.tls_min_version)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_verify_hostname_default_and_config_file(self):
        config = DxlClientConfig(broker_ca_bundle="ca.crt",
                                 cert_file="client.crt",
                                 private_key="client.key",
                                 brokers=[Broker.parse("ssl://b1")])
        self.assertFalse(config.verify_hostname)
        config.verify_hostname = "yes"
        self.assertTrue(config.verify_hostname)
        with self.assertRaises(ValueError):
            config.verify_hostname = "maybe"

        temp_dir = tempfile.mkdtemp()
        try:
            config_file = os.path.join(temp_dir, "dxlclient.config")
            with open(config_file, "w") as handle:
                handle.write(
                    "[General]\nVerifyHostname = true\n"
                    "[Certs]\nBrokerCertChain = ca.crt\n"
                    "CertFile = client.crt\nPrivateKey = client.key\n"
                    "[Brokers]\nb1 = b1;8883;broker1\n")
            config = DxlClientConfig.create_dxl_config_from_file(config_file)
            self.assertTrue(config.verify_hostname)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_ipv6_broker_parsing(self):
        broker = Broker.parse("ssl://[::1]:8883")
        self.assertEqual("::1", broker.host_name)
        self.assertEqual(8883, broker.port)

        broker = Broker.parse("ssl://[fe80::1]")
        self.assertEqual("fe80::1", broker.host_name)
        self.assertEqual(8883, broker.port)

        # Config file broker line with an IPv6 address
        broker = Broker(host_name="none")
        broker._parse("{guid};8883;broker.example;2001:db8::10")
        self.assertEqual("{guid}", broker.unique_id)
        self.assertEqual("broker.example", broker.host_name)
        self.assertEqual("2001:db8::10", broker.ip_address)
        self.assertEqual("{guid};8883;broker.example;2001:db8::10",
                         broker._to_broker_string())

    def test_ipv6_proxy_address_validation_and_management_url(self):
        from dxlclient.client_config import _validate_proxy_address
        from dxlclient._cli._management_service import ManagementService

        _validate_proxy_address("::1")
        _validate_proxy_address("[::1]")
        _validate_proxy_address("127.0.0.1")

        svc = ManagementService("::1", 8443, "admin", "secret", verify=True)
        self.assertEqual("https://[::1]:8443/remote", svc._base_url)
        svc_bracketed = ManagementService("[::1]", 8443, "admin", "secret", verify=True)
        self.assertEqual("https://[::1]:8443/remote", svc_bracketed._base_url)


class CsrKeyOptionsTest(unittest.TestCase):
    """
    Certificate requests can be generated with larger RSA keys or EC keys
    (FIPS 140-3 profiles of ePO 5.10 SP1 Update 7).
    """

    @staticmethod
    def _load_csr(pem_text):
        from cryptography import x509
        return x509.load_pem_x509_csr(
            pem_text.encode() if isinstance(pem_text, str) else pem_text)

    def test_rsa_3072_request(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import rsa
        from dxlclient._cli._crypto import CsrAndPrivateKeyGenerator, X509Name
        generator = CsrAndPrivateKeyGenerator(X509Name("client"), key_bits=3072)
        request = self._load_csr(generator.csr)
        self.assertTrue(request.is_signature_valid)
        self.assertIsInstance(request.signature_hash_algorithm, hashes.SHA256)
        self.assertIsInstance(request.public_key(), rsa.RSAPublicKey)
        self.assertEqual(3072, request.public_key().key_size)

    def test_ec_request(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from dxlclient._cli._crypto import CsrAndPrivateKeyGenerator, X509Name
        generator = CsrAndPrivateKeyGenerator(X509Name("client"), key_type="ec",
                                              curve="secp384r1")
        request = self._load_csr(generator.csr)
        self.assertTrue(request.is_signature_valid)
        self.assertIsInstance(request.signature_hash_algorithm, hashes.SHA256)
        self.assertIsInstance(request.public_key(), ec.EllipticCurvePublicKey)
        self.assertEqual("secp384r1", request.public_key().curve.name)

    def test_invalid_key_options(self):
        from dxlclient._cli._crypto import CsrAndPrivateKeyGenerator, X509Name
        with self.assertRaises(ValueError):
            CsrAndPrivateKeyGenerator(X509Name("client"), key_bits=1024)
        with self.assertRaises(ValueError):
            CsrAndPrivateKeyGenerator(X509Name("client"), key_type="dsa")


class ServiceRegistrationRetryTest(unittest.TestCase):
    """
    A failing (re-)registration request must not stop the TTL timer of a
    service, otherwise the service silently disappears from the fabric.
    """

    def _create_handler(self, sync_request_side_effect):
        client = MagicMock()
        client.connected = True
        client.sync_request = MagicMock(side_effect=sync_request_side_effect)
        info = ServiceRegistrationInfo(client, "/test/service")
        info.add_topic("/test/service/topic", MockRequestCallback())
        handler = _ServiceRegistrationHandler(client, info)
        return client, handler

    def test_timer_is_rescheduled_when_registration_raises(self):
        client, handler = self._create_handler(
            WaitTimeoutException("timeout"))
        try:
            handler._timer_active = True
            handler._timer_callback()

            self.assertTrue(client.sync_request.called)
            self.assertIsNotNone(handler.ttl_timer)
            self.assertAlmostEqual(
                _ServiceRegistrationHandler._REGISTER_RETRY_DELAY,
                handler.ttl_timer.interval)
            self.assertEqual(0, handler.get_register_time())
        finally:
            handler.stop_timer()
            handler.destroy(unregister=False)

    def test_timer_is_rescheduled_with_ttl_after_success(self):
        request = Request("/mcafee/service/dxl/svcregistry/register")
        client, handler = self._create_handler(
            lambda req, timeout: Response(request))
        try:
            handler._timer_active = True
            handler._timer_callback()

            self.assertIsNotNone(handler.ttl_timer)
            self.assertAlmostEqual(handler.ttl * 60, handler.ttl_timer.interval)
            self.assertGreater(handler.get_register_time(), 0)
        finally:
            handler.stop_timer()
            handler.destroy(unregister=False)

    def test_timer_is_not_rescheduled_after_stop_during_request(self):
        request = Request("/mcafee/service/dxl/svcregistry/register")
        handler_ref = []

        def stop_during_request(req, timeout):
            handler_ref[0].stop_timer()
            return Response(request)

        _, handler = self._create_handler(stop_during_request)
        handler_ref.append(handler)
        try:
            handler._timer_active = True
            handler._timer_callback()

            self.assertIsNone(handler.ttl_timer)
            self.assertFalse(handler._timer_active)
        finally:
            handler.stop_timer()
            handler.destroy(unregister=False)


class MonotonicClockTest(unittest.TestCase):
    """
    Timeouts, deadlines and the service TTL are durations: a wall-clock step
    (NTP, DST, VM resume) must neither extend nor cut them short. Only
    time.monotonic() may be consulted; time.time() raises in every test.
    """

    @staticmethod
    def _patch_clock(module, monotonic_values):
        time_patch = patch(module + ".time")
        time_mock = time_patch.start()
        time_mock.monotonic.side_effect = monotonic_values
        time_mock.time.side_effect = AssertionError("wall clock used")
        return time_patch, time_mock

    def test_sync_request_deadline_uses_the_monotonic_clock(self):
        request_manager = RequestManager(MockDxlClient())
        request = Request(destination_topic="/test/service")
        request_manager.sync_wait_message_condition = MagicMock()
        time_patch, time_mock = self._patch_clock(
            "dxlclient._request_manager", [100.0, 100.25, 101.0])
        try:
            with self.assertRaises(WaitTimeoutException):
                request_manager.wait_for_response(request, 1.0)
        finally:
            time_patch.stop()
        # deadline 101.0: waited for the remaining 0.75 s, then timed out
        request_manager.sync_wait_message_condition.wait.assert_called_once_with(0.75)
        self.assertEqual(3, time_mock.monotonic.call_count)

    def test_packet_ack_wait_uses_the_monotonic_clock(self):
        import dxlclient.client as client_module
        fake_client = MagicMock()
        fake_client._acked_packets = set()
        fake_client._MAX_PACKET_ACK_WAIT = 30
        time_patch, time_mock = self._patch_clock(
            "dxlclient.client", [500.0, 510.0, 530.0])
        try:
            with self.assertRaises(WaitTimeoutException):
                DxlClient._wait_for_packet_ack(
                    fake_client, client_module.mqtt.MQTT_ERR_SUCCESS, 42,
                    "test packet")
        finally:
            time_patch.stop()
        self.assertEqual(
            [((30,),), ((20,),)],
            fake_client._wait_packet_ack_condition.wait.call_args_list)
        self.assertEqual(3, time_mock.monotonic.call_count)

    def _registration_info(self):
        info = ServiceRegistrationInfo(MagicMock(), "/test/service")
        info._registration_sync = MagicMock()
        return info

    def test_registration_wait_uses_the_monotonic_clock(self):
        info = self._registration_info()
        time_patch, _ = self._patch_clock(
            "dxlclient.service", [100.9, 101.0, 110.9])
        try:
            with self.assertRaises(DxlException):
                info._wait_for_registration(10)
        finally:
            time_patch.stop()
            info._destroy(unregister=False)
        # float deadline 110.9 (no truncation to whole seconds): 9.9 s left
        wait_args = info._registration_sync.wait.call_args_list
        self.assertEqual(1, len(wait_args))
        self.assertAlmostEqual(9.9, wait_args[0][0][0])

    def test_unregistration_wait_uses_the_monotonic_clock(self):
        info = self._registration_info()
        time_patch, _ = self._patch_clock(
            "dxlclient.service", [100.9, 101.0, 110.9])
        try:
            with self.assertRaises(DxlException):
                info._wait_for_unregistration(10)
        finally:
            time_patch.stop()
            info._destroy(unregister=False)
        wait_args = info._registration_sync.wait.call_args_list
        self.assertEqual(1, len(wait_args))
        self.assertAlmostEqual(9.9, wait_args[0][0][0])

    def _registered_handler(self, register_clock):
        client = MagicMock()
        client.connected = True
        info = ServiceRegistrationInfo(client, "/test/service")
        info.add_topic("/test/service/topic", MockRequestCallback())
        handler = _ServiceRegistrationHandler(client, info)
        time_patch, _ = self._patch_clock("dxlclient.service", [register_clock])
        try:
            handler.update_register_time()
        finally:
            time_patch.stop()
        return client, handler

    def test_unregister_is_sent_within_the_ttl_on_the_monotonic_clock(self):
        client, handler = self._registered_handler(1000.0)
        try:
            self.assertEqual(1000, handler.get_register_time())
            # exactly at the TTL boundary: still registered at the broker
            time_patch, _ = self._patch_clock(
                "dxlclient.service", [1000.0 + handler.ttl * 60])
            try:
                handler.send_unregister_service_event()
            finally:
                time_patch.stop()
            self.assertEqual(1, client.sync_request.call_count)
            from dxlclient.service import _ServiceManager
            self.assertEqual(
                _ServiceManager.DXL_SERVICE_UNREGISTER_REQUEST_CHANNEL,
                client.sync_request.call_args[0][0].destination_topic)
        finally:
            handler.destroy(unregister=False)

    def test_unregister_is_omitted_after_the_ttl_on_the_monotonic_clock(self):
        client, handler = self._registered_handler(1000.0)
        try:
            time_patch, _ = self._patch_clock(
                "dxlclient.service", [1000.0 + handler.ttl * 60 + 1])
            try:
                handler.send_unregister_service_event()
            finally:
                time_patch.stop()
            self.assertEqual(0, client.sync_request.call_count)
        finally:
            handler.destroy(unregister=False)


class ConnectFailureTest(BaseClientTest):
    """
    A failed connect() must not leave the MQTT network loop thread running
    in the background (it kept reconnecting forever, ignoring
    ``connect_retries``, and blocked the loop of a later successful connect).
    """

    @attr('system')
    def test_tls_min_version_is_applied_to_the_ssl_context(self):
        import ssl
        skip_unless_broker_reachable(self)
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        config.connect_retries = 0
        with self.create_client_from_config(config) as client:
            context = client._client._ssl_context
            self.assertEqual(ssl.TLSVersion.TLSv1_2, context.minimum_version)
            client.connect()
            self.assertTrue(client.connected)
            negotiated = self._negotiated_tls_version(client)
            client.disconnect()

        # Whether a TLS 1.3 minimum can be met depends on the broker: the
        # upstream Docker Hub image (OpenSSL 1.0.2) stops at TLS 1.2, the
        # broker fork's OpenSSL 4 image negotiates 1.3. Either way the floor
        # must be applied: with 1.3 the client connects exactly when the
        # broker offered 1.3 above, and fails cleanly otherwise.
        config.tls_min_version = "1.3"
        with self.create_client_from_config(config) as client:
            self.assertEqual(ssl.TLSVersion.TLSv1_3,
                             client._client._ssl_context.minimum_version)
            if negotiated == "TLSv1.3":
                client.connect()
                self.assertTrue(client.connected)
                self.assertEqual("TLSv1.3",
                                 self._negotiated_tls_version(client))
                client.disconnect()
            else:
                with self.assertRaises(DxlException):
                    client.connect()
                self.assertFalse(client.connected)

    @staticmethod
    def _negotiated_tls_version(client):
        """TLS version of the connected client's socket (e.g. ``TLSv1.3``)"""
        sock = client._client._sock
        # The WebSocket transport wraps the TLS socket
        sock = getattr(sock, "_socket", sock)
        return sock.version()

    @attr('system')
    def test_reconnect_path_starts_its_thread_under_the_lock(self):
        """
        The automatic reconnect must not start a second, untracked connect
        thread while connect() holds the lock.

        Third round of the same defect: Gemini reported the unlocked check in
        connect() (G-2), that call site was fixed, then _disconnect() turned
        out to read the same field unlocked, and then _on_disconnect_run - the
        other caller of _start_connect_thread - was still unguarded. This pins
        the invariant at the field rather than at a call site: whoever starts a
        connect thread holds _connect_lock while doing it.
        """
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        config.connect_retries = 0

        with self.create_client_from_config(config) as client:
            held = []

            real_thread = threading.Thread

            def recording_thread(*args, **kwargs):
                # Only the connect thread: paho starts its own network loop
                # thread through the same module, and that one has no business
                # holding this lock.
                if kwargs.get("target") == client._connect_thread_main:
                    # _connect_lock is an RLock, so acquire(blocking=False) from
                    # the same thread succeeds whether or not it is held - ask
                    # the lock object itself instead.
                    held.append(client._connect_lock._is_owned())
                return real_thread(*args, **kwargs)

            with patch("dxlclient.client.threading.Thread", recording_thread):
                thread, box = client._start_connect_thread(connect_retries=0)
                thread.join(10)

            self.assertEqual([True], held,
                             "the connect thread was started without the lock")
            # The result belongs to this attempt rather than to a shared
            # attribute, so a reconnect starting in the meantime cannot blank
            # the value the caller is waiting for.
            self.assertIn("result", box)
            second, second_box = client._start_connect_thread(connect_retries=0)
            second.join(10)
            self.assertIsNot(box, second_box)

    def test_disconnect_terminates_a_running_reconnect_thread(self):
        """
        disconnect() on a client that is not connected has to stop an automatic
        reconnect, not only the network loop. Otherwise destroy() sets _config
        and _client to None underneath a thread that is still running with
        connect_retries=-1.
        """
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        good_brokers = config.brokers
        bad = [Broker(host_name=good_brokers[0].host_name, port=1)]
        config.brokers = bad
        config.websocket_brokers = bad
        config.connect_retries = -1
        config.reconnect_delay = 0.1

        with self.create_client_from_config(config) as client:
            thread, _ = client._start_connect_thread(connect_retries=-1)
            self.assertTrue(thread.is_alive())

            client.disconnect()

            thread.join(15)
            self.assertFalse(thread.is_alive(),
                             "disconnect() left the reconnect thread running")
            self.assertIsNone(client._thread)

    @attr('system')
    def test_failed_connect_does_not_start_mqtt_loop(self):
        skip_unless_broker_reachable(self)
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        # ``config.brokers`` returns the WebSocket broker list when the
        # WebSocket transport is configured, so replace both lists.
        good_brokers = config.brokers
        good_websocket_brokers = config.websocket_brokers
        bad_brokers = [Broker(host_name=good_brokers[0].host_name, port=1)]
        config.brokers = bad_brokers
        config.websocket_brokers = bad_brokers
        config.connect_retries = 0
        config.reconnect_delay = 0.1

        with self.create_client_from_config(config) as client:
            with self.assertRaises(DxlException):
                client.connect()

            self.assertFalse(client.connected)
            self.assertIsNone(client._client._thread)

            # A subsequent connect against a reachable broker must work
            config.brokers = good_brokers
            config.websocket_brokers = good_websocket_brokers
            client.connect()
            self.assertTrue(client.connected)
            client.disconnect()
            self.assertFalse(client.connected)

    def test_failed_connect_does_not_wait_for_connect_callback(self):
        """
        When the connect thread gives up without starting the MQTT loop
        there is no connect callback pending; ``connect()`` used to wait
        ``_DEFAULT_CONNECT_WAIT`` (10 s) for it anyway before raising.
        """
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        bad_brokers = [Broker(host_name="127.0.0.1", unique_id="bad",
                              ip_address="127.0.0.1", port=1)]
        config.brokers = bad_brokers
        config.websocket_brokers = bad_brokers
        config.connect_retries = 0
        config.reconnect_delay = 0.1

        with self.create_client_from_config(config) as client:
            waits = []
            original_wait = client._connected_wait_condition.wait

            def recording_wait(timeout=None):
                waits.append(timeout)
                return original_wait(timeout)

            client._connected_wait_condition.wait = recording_wait
            with self.assertRaises(DxlException):
                client.connect()

            self.assertFalse(client.connected)
            self.assertIsNone(client._client._thread)
            self.assertEqual([], waits)

    def test_concurrent_connect_raises_instead_of_crashing(self):
        """
        Two threads calling ``connect()`` at the same time both passed the
        "already connecting" check, both started a connect thread, and the
        first one to finish cleared ``_thread`` while the other was still
        polling it -> AttributeError on None (G-2 in gemini.md). The second
        caller must get the documented DxlException, exactly one connect
        thread must run, and the first caller must fail normally.
        """
        config = DxlClientConfig.create_dxl_config_from_file(
            client_config_path())
        bad_brokers = [Broker(host_name="127.0.0.1", unique_id="bad",
                              ip_address="127.0.0.1", port=1)]
        config.brokers = bad_brokers
        config.websocket_brokers = bad_brokers
        config.connect_retries = 0
        config.reconnect_delay = 0.1

        with self.create_client_from_config(config) as client:
            inner = client  # the DxlClient itself; client._client is paho
            loops = []
            original_loop = inner._loop_until_connected

            def counting_loop(connect_retries):
                loops.append(threading.current_thread().name)
                return original_loop(connect_retries)

            inner._loop_until_connected = counting_loop

            # Widen the race window: the first caller is held between the
            # "already connecting" checks and the actual thread start.
            entered = threading.Event()
            release = threading.Event()
            original_start = inner._start_connect_thread
            starts = []

            def slow_start(connect_retries=-1):
                starts.append(threading.current_thread().name)
                if len(starts) == 1:
                    entered.set()
                    release.wait(5)
                return original_start(connect_retries=connect_retries)

            inner._start_connect_thread = slow_start

            outcomes = {}

            def call_connect(name):
                try:
                    client.connect()
                    outcomes[name] = "connected"
                except DxlException as ex:
                    outcomes[name] = str(ex)
                except Exception as ex: # pylint: disable=broad-except
                    outcomes[name] = "%s: %s" % (type(ex).__name__, ex)

            first = threading.Thread(target=call_connect, args=("first",))
            first.start()
            self.assertTrue(entered.wait(5), "first connect did not start")
            second = threading.Thread(target=call_connect, args=("second",))
            second.start()
            # Give the second caller time to run into the checks (it must
            # block on the lock or raise; it must not start a thread).
            time.sleep(0.5)
            release.set()
            first.join(10)
            second.join(10)
            self.assertFalse(first.is_alive() or second.is_alive())

            self.assertEqual("Failed to establish connection", outcomes["first"])
            self.assertEqual("Already trying to connect", outcomes["second"])
            self.assertEqual(1, len(loops), "a second connect thread ran: %r" % outcomes)
            self.assertEqual(1, len(starts))
            self.assertIsNone(inner._thread)
            self.assertFalse(client.connected)

    def create_client_from_config(self, config):
        from dxlclient.test.base_test import TestDxlClient
        return TestDxlClient(config)


if __name__ == '__main__':
    unittest.main()
