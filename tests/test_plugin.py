"""Test del plugin, solo libreria standard e nessuna rete.
Uso: python3 -m unittest discover -s tests -v   (serve Pillow per l'autotest di foto-griglie.py)
Gli script con un autotest interno vengono eseguiti cosi' come sono; qui sotto ci sono i test di quelli che non lo hanno."""
import json, os, pathlib, subprocess, sys, tempfile, unittest

SKILLS = pathlib.Path(__file__).resolve().parent.parent / "skills"
COMUNI = SKILLS / "cerca-abbigliamento" / "scripts"
SENZA_AUTOTEST = {"contatori.py", "pausa-hook.py", "token-sessione.py"}  # provati qui sotto


def esegui(script, *args, casa):
    # HOME temporanea: nessun test tocca i file veri dell'utente
    env = dict(os.environ, HOME=casa, USERPROFILE=casa)
    return subprocess.run([sys.executable, str(script), *args], cwd=casa, env=env, capture_output=True, text=True, timeout=120)


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.casa = d.name

    def run_ok(self, script, *args):
        r = esegui(script, *args, casa=self.casa)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        return r.stdout


class Autotest(Base):
    def test_autotest_di_ogni_script(self):
        for script in sorted(SKILLS.glob("*/scripts/*.py")):
            if script.name in SENZA_AUTOTEST:
                continue
            with self.subTest(script=script.name):
                # uno script nuovo senza autotest fa fallire il test: aggiungilo o mettilo in SENZA_AUTOTEST
                out = self.run_ok(script, "--autotest" if script.name == "log-ricerca.py" else "autotest")
                self.assertIn("autotest ok", out)


class Contatori(Base):
    script = COMUNI / "contatori.py"

    def test_scrivi_e_somma(self):
        self.run_ok(self.script, "scrivi", "c", "ovs", "esito=ok", "letti=8", "idonei=3", "crediti=2")
        self.run_ok(self.script, "scrivi", "c", "zara", "esito=errore", "letti=-", "errore=429")
        out = self.run_ok(self.script, "somma", "c")
        self.assertIn("letti 8 (1 negozi senza il dato)", out)  # un dato mancante non diventa zero in silenzio
        self.assertIn("idonei 3", out)

    def test_rifiuta_valori_non_validi(self):
        for coppia in ("letti=tanti", "inventata=1", "via=a|b"):
            with self.subTest(coppia=coppia):
                self.assertEqual(esegui(self.script, "scrivi", "c", "ovs", coppia, casa=self.casa).returncode, 2)

    def test_cartella_che_e_un_file(self):
        pathlib.Path(self.casa, "cont.txt").write_text("x\ny\n", encoding="utf-8")
        self.run_ok(self.script, "scrivi", "cont.txt", "ovs", "esito=ok")
        self.assertTrue(pathlib.Path(self.casa, "contatori", "ovs.txt").is_file())


class PausaHook(Base):
    script = COMUNI / "pausa-hook.py"

    def test_senza_cartella_hooks_non_crea_nulla(self):
        self.assertIn("non necessaria", self.run_ok(self.script, "avvia"))
        self.assertFalse(pathlib.Path(self.casa, ".claude").exists())

    def test_avvia_e_fine(self):
        hooks = pathlib.Path(self.casa, ".claude", "hooks")
        hooks.mkdir(parents=True)
        self.assertIn("attiva", self.run_ok(self.script, "avvia"))
        self.assertTrue((hooks / ".pausa").is_file())
        self.assertIn("tolta", self.run_ok(self.script, "fine"))
        self.assertFalse((hooks / ".pausa").exists())
        self.assertIn("non necessaria", self.run_ok(self.script, "fine"))


class TokenSessione(Base):
    script = COMUNI / "token-sessione.py"

    def test_senza_trascrizioni(self):
        self.assertEqual(self.run_ok(self.script, "--dir", "nulla").strip(), "non disponibile")

    def test_somma_e_non_conta_due_volte(self):
        msg = lambda uscita: json.dumps({"type": "assistant", "timestamp": "2026-12-24T10:00:00Z",
                                         "message": {"id": "m1", "model": "x", "usage": {"input_tokens": 100, "output_tokens": uscita}}})
        progetto = pathlib.Path(self.casa, "p", "progetto")
        progetto.mkdir(parents=True)
        (progetto / "s.jsonl").write_text(msg(5) + "\n" + msg(20) + "\n", encoding="utf-8")  # streaming: stessa risposta ripetuta
        out = self.run_ok(self.script, "--dir", "p")
        self.assertIn("token_in=100 token_out=20 ", out)
        self.assertIn("messaggi=1 ", out)


if __name__ == "__main__":
    unittest.main()
