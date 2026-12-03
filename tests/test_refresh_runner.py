import importlib.util
from pathlib import Path
from threading import Event, Thread
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('refresh_runner',Path(__file__).resolve().parents[1]/'collector/refresh-market.py')
runner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class RefreshRunner(unittest.TestCase):
    def test_a_blocked_source_does_not_delay_other_sources(self):
        stop,release,progress=Event(),Event(),Event()
        counts={'fast':0,'slow':0}
        def refresh(provider):
            if provider=='slow':release.wait(2)
            return {'provider':provider}
        def record(result):
            counts[result['provider']]+=1
            if counts['fast']>=3:progress.set();stop.set()
        with patch.object(runner,'refresh',side_effect=refresh):
            threads=[Thread(target=runner.watch_provider,args=(p,.02,stop,record)) for p in ['fast','slow']]
            for thread in threads:thread.start()
            try:
                self.assertTrue(progress.wait(1))
                self.assertGreaterEqual(counts['fast'],3)
                self.assertEqual(counts['slow'],0)
            finally:
                stop.set();release.set()
                for thread in threads:thread.join(2)


if __name__=='__main__':unittest.main()
