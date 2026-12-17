"""DGX-2328: apagado = sin nodo. El agente del Mac borra SU Node solo cuando la VM ya está parada, y nunca al encender."""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "mac-node" / "mac-worker-agent.py"
spec = importlib.util.spec_from_file_location("mac_worker_agent", RUTA)
agente = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agente)


class Apaga(unittest.TestCase):
    def _aplica(self, enabled, vm_arriba_tras_stop):
        arriba = iter([True, vm_arriba_tras_stop])
        with mock.patch.object(agente, "run", return_value=0) as run, \
                mock.patch.object(agente, "colima_arriba", side_effect=lambda: next(arriba)), \
                mock.patch.object(agente.subprocess, "run", return_value=mock.Mock(returncode=0, stderr="")) as sub:
            raw = '{"workers": {"mac-air": {"enabled": %s}}}' % ("true" if enabled else "false")
            self.assertEqual(agente.aplica(raw, "mac-air", 501, None, "/k/kubeconfig"), enabled)
        return run, sub

    def test_con_la_vm_parada_borra_solo_su_nodo(self):
        run, sub = self._aplica(False, vm_arriba_tras_stop=False)
        run.assert_any_call([agente.COLIMA, "stop", agente.PERFIL])
        sub.assert_called_once()
        self.assertEqual(sub.call_args.args[0],
                         [agente.KUBECTL, "--kubeconfig", "/k/kubeconfig", "delete", "node", "mac-air", "--ignore-not-found"])

    def test_si_la_vm_sigue_arriba_el_nodo_se_queda(self):
        _, sub = self._aplica(False, vm_arriba_tras_stop=True)
        sub.assert_not_called()

    def test_al_encender_no_borra_nada(self):
        _, sub = self._aplica(True, vm_arriba_tras_stop=True)
        sub.assert_not_called()


if __name__ == "__main__":
    unittest.main()
