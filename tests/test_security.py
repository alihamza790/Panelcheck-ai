import os
import unittest

os.environ["JWT_SECRET"] = "test-secret-with-more-than-thirty-two-characters"

from project.security import create_token, decode_token, hash_password, verify_password


class PasswordTests(unittest.TestCase):
    def test_password_hash_verifies_only_the_original_password(self) -> None:
        stored_hash = hash_password("correct horse battery")

        self.assertTrue(verify_password("correct horse battery", stored_hash))
        self.assertFalse(verify_password("incorrect password", stored_hash))

    def test_password_hash_rejects_short_passwords(self) -> None:
        with self.assertRaises(ValueError):
            hash_password("short")


class TokenTests(unittest.TestCase):
    def test_signed_access_token_round_trips(self) -> None:
        token = create_token(42, 3, "access", 60)

        claims = decode_token(token, "access")

        self.assertEqual(claims["sub"], "42")
        self.assertEqual(claims["ver"], 3)

    def test_token_rejects_wrong_type_expiry_and_tampering(self) -> None:
        token = create_token(42, 0, "access", 60)
        expired_token = create_token(42, 0, "access", 0)
        tampered_token = f"{token[:-1]}{'A' if token[-1] != 'A' else 'B'}"

        with self.assertRaises(ValueError):
            decode_token(token, "refresh")
        with self.assertRaises(ValueError):
            decode_token(expired_token, "access")
        with self.assertRaises(ValueError):
            decode_token(tampered_token, "access")


if __name__ == "__main__":
    unittest.main()
