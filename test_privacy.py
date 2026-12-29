import secrets
import tempfile
import unittest
from contextlib import closing
from itertools import permutations
from pathlib import Path

from governance import erase, initialize, stop
from rota import ADMIN, HEADER, TEAM, ingest, initial, transaction
from vault import Vault, backup, load_crypto


def row(number, phone, email):
    return f"{number},Sample,{phone},{email},Site,2027-01-10,Ana,Novo,"


def seed(state):
    state["control"] = initialize(dict.fromkeys([*TEAM, ADMIN], ()), "Sample")
    ingest(state, HEADER + "\n" + row(100, "10911110001", "first@example.invalid"))
    return True


def remove(state):
    erase(state, state["leads"][0], "Deletion")
    return "purge"


class ContactRestrictions(unittest.TestCase):
    def test_connected_rows_in_every_order(self):
        linked = [
            row(500, "10911110002", "FIRST@example.invalid"),
            row(501, "10911110002", "second@example.invalid"),
            row(502, "10911110003", "second@example.invalid"),
        ]
        independent = row(503, "10911110004", "independent@example.invalid")
        for erased in (False, True):
            for order in permutations(range(3)):
                with self.subTest(erased=erased, order=order):
                    state = initial()
                    seed(state)
                    if erased:
                        remove(state)
                    else:
                        stop(state, state["leads"][0])
                    before = len(state["sources"])
                    batch = [linked[i] for i in order]
                    batch.insert(1, independent)
                    ingest(state, "\n".join([HEADER, *batch]))
                    report = {n: (status, reason) for n, status, reason in state["report"]}
                    for n in (2, 4, 5):
                        self.assertEqual(report[n][0], "Rejeitado")
                        self.assertIn("privacidade", report[n][1])
                    self.assertIn(report[3][0], ("Aceito", "Corrigido"))
                    self.assertEqual(state["sources"][before:], [independent.split(",")])
                    self.assertEqual(len(state["leads"]), 2)
                    self.assertEqual(state["leads"][-1]["mail"], "independent@example.invalid")
                    self.assertFalse(state["rejected"])


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            load_crypto()
        except SystemExit as error:
            raise unittest.SkipTest("Install requirements.txt for vault tests") from error

    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.active = self.root / "rota.safe"
        self.copy = self.root / "backup-test.safe"
        self.output = self.root / "restaurado.safe"
        self.phrase = secrets.token_urlsafe(32)
        self.change(seed)
        backup(self.active, self.copy, self.phrase)

    def change(self, operation):
        with closing(Vault(self.active, self.phrase)) as vault:
            return transaction(vault, operation)

    def assert_refused(self):
        with self.assertRaisesRegex(ValueError, "privacidade"):
            backup(self.copy, self.output, self.phrase)
        self.assertFalse(self.output.exists())

    def test_pre_removal_copy_is_refused(self):
        self.change(remove)
        self.assert_refused()
        state = self.change(lambda _: False)
        self.assertEqual(state["leads"][0]["mail"], "")
        self.assertTrue(state["control"]["denied"])

    def test_missing_marker_is_refused(self):
        (self.root / "rota.guard").unlink()
        self.assert_refused()

    def test_current_copy_restores_with_restrictions(self):
        self.change(remove)
        current = self.root / "backup-current.safe"
        backup(self.active, current, self.phrase)
        backup(current, self.output, self.phrase)
        self.assertTrue(self.output.read_bytes() == self.active.read_bytes())
        self.active.replace(self.root / "original.safe")
        self.output.replace(self.active)
        state = self.change(lambda _: False)
        ingest(state, HEADER + "\n" + row(777, "", "first@example.invalid"))
        self.assertEqual(state["report"][0][1], "Rejeitado")
        self.assertIn("privacidade", state["report"][0][2])
        self.assertEqual(len(state["leads"]), 1)
        self.assertFalse(state["leads"][0]["mail"])
