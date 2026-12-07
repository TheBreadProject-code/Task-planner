import json
import unittest

from common.protocol import (MAX_MESSAGE_SIZE, MsgType, ProtocolError, decode,
                             encode)


class EncodeTest(unittest.TestCase):
    def test_encode_ends_with_newline_and_is_valid_json(self):
        data = encode(MsgType.ADD_TASK, {"title": "Тест"}, 7)
        self.assertTrue(data.endswith(b"\n"))
        obj = json.loads(data)
        self.assertEqual(obj, {"type": "add_task", "request_id": 7,
                               "payload": {"title": "Тест"}})

    def test_encode_keeps_cyrillic_readable(self):
        self.assertIn("Привет".encode(), encode("ok", {"m": "Привет"}))

    def test_encode_without_request_id(self):
        self.assertNotIn("request_id", json.loads(encode(MsgType.TASKS)))

    def test_encode_too_large(self):
        with self.assertRaises(ProtocolError):
            encode("ok", {"x": "a" * MAX_MESSAGE_SIZE})


class DecodeTest(unittest.TestCase):
    def test_roundtrip(self):
        msg = decode(encode(MsgType.VOTE, {"id": 1}, 2))
        self.assertEqual(msg["type"], "vote")
        self.assertEqual(msg["payload"], {"id": 1})
        self.assertEqual(msg["request_id"], 2)

    def test_missing_payload_defaults_to_empty(self):
        self.assertEqual(decode(b'{"type": "list_tasks"}')["payload"], {})

    def test_invalid_messages(self):
        bad = [b"not json", b"[1, 2]", b'{"payload": {}}', b'{"type": ""}',
               b'{"type": 5}', b'{"type": "x", "payload": []}',
               b'{"type": "x", "request_id": "1"}', b"\xff\xfe",
               b"x" * (MAX_MESSAGE_SIZE + 1)]
        for line in bad:
            with self.subTest(line=line[:40]):
                with self.assertRaises(ProtocolError):
                    decode(line)


if __name__ == "__main__":
    unittest.main()
